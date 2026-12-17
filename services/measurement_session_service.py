"""Business rules for measurement sessions: registration, device steps, snapshots."""
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from entities import Device, Driver, MeasurementSession, Vehicle
from services.constants import FIELD_GROSS_PRESET
from services.measurement_service import MeasurementService


def _json_primitive(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dict):
        return {str(key): _json_primitive(item) for key, item in value.items()}
    if isinstance(value, (tuple, list, set)):
        return [_json_primitive(item) for item in value]
    return value


@dataclass(frozen=True)
class DeviceStep:
    """One bay-operator action on the device and the session step it leads to."""
    name: str
    allowed_from: frozenset[str]
    success_state: str
    next_step: str


DEVICE_STEPS = {
    # Re-loading the preset is allowed until Start, e.g. after a typo fix.
    "load-preset": DeviceStep("load-preset", frozenset({"NONE", "PRESET_LOADED"}), "PRESET_SET", "PRESET_LOADED"),
    "start": DeviceStep("start", frozenset({"PRESET_LOADED"}), "ACTIVE", "STARTED"),
    "end": DeviceStep("end", frozenset({"STARTED"}), "COMPLETED", "ENDED"),
}


class MeasurementSessionService:
    """Own session workflow rules; controllers stay thin."""

    # ------------------------------------------------------------------ access
    @staticmethod
    def visible_sessions_filter(principal):
        """WHERE clause for the sessions a principal may list, or None for all."""
        if principal.role == "ADMIN":
            return None
        if principal.role == "DISPATCHER":
            return MeasurementSession.registered_by == principal.id
        # OPERATOR: own sessions plus every booking waiting for a bay operator.
        return or_(MeasurementSession.operator_id == principal.id,
                   MeasurementSession.status == "REGISTERED")

    @staticmethod
    def can_access(session: MeasurementSession, principal) -> bool:
        if principal.role == "ADMIN":
            return True
        if principal.role == "DISPATCHER":
            return session.registered_by == principal.id
        return session.operator_id == principal.id or session.status == "REGISTERED"

    # ------------------------------------------------------------ registration
    @staticmethod
    def _default_device_id(db: Session) -> int:
        active = db.scalars(select(Device.id).where(Device.is_active.is_(True)).limit(2)).all()
        if len(active) != 1:
            raise HTTPException(422, "Cần chỉ định device_id (không có đúng một thiết bị đang hoạt động)")
        return active[0]

    def create_registration(self, db: Session, payload, principal) -> MeasurementSession:
        device_id = payload.device_id or self._default_device_id(db)
        for field, model, row_id in (("driver_id", Driver, payload.driver_id),
                                     ("vehicle_id", Vehicle, payload.vehicle_id),
                                     ("device_id", Device, device_id)):
            row = db.get(model, row_id)
            if row is None:
                raise HTTPException(422, f"{field}={row_id} không tồn tại")
            if not row.is_active:
                raise HTTPException(409, f"{field}={row_id} đang bị vô hiệu hóa")
        code = payload.session_code or f"DK-{datetime.now():%y%m%d-%H%M%S}-{secrets.token_hex(2).upper()}"
        if db.scalar(select(MeasurementSession.id).where(MeasurementSession.session_code == code)):
            raise HTTPException(409, "session_code đã được sử dụng; hãy chọn mã khác")
        session = MeasurementSession(
            session_code=code, status="REGISTERED",
            # operator_id is NOT NULL; it holds the booker until a bay operator accepts.
            operator_id=principal.id, registered_by=principal.id,
            driver_id=payload.driver_id, vehicle_id=payload.vehicle_id, device_id=device_id,
            preset=payload.preset, target_quantity=payload.target_quantity,
            target_quantity_unit=payload.target_quantity_unit,
        )
        db.add(session)
        return session

    @staticmethod
    def accept(db: Session, session_id: int, principal) -> bool:
        """Atomically hand a REGISTERED booking to the accepting bay operator."""
        result = db.execute(update(MeasurementSession).where(
            MeasurementSession.id == session_id,
            MeasurementSession.status == "REGISTERED",
        ).values(status="IN_PROGRESS", operator_id=principal.id,
                 started_at=datetime.now(timezone.utc)))
        db.commit()
        return result.rowcount == 1

    # ------------------------------------------------------------ device steps
    @staticmethod
    def check_device_step(session: MeasurementSession, step: DeviceStep) -> None:
        if session.status != "IN_PROGRESS" or session.capture_status != "NOT_CAPTURED":
            raise HTTPException(409, "Chỉ thao tác thiết bị khi phiên đang thực hiện và chưa chốt số")
        if session.delivery_step not in step.allowed_from:
            raise HTTPException(409, f"Bước '{step.name}' không hợp lệ khi phiên đang ở bước {session.delivery_step}")
        if step.name == "load-preset" and not session.target_quantity:
            raise HTTPException(409, "Phiên chưa có lượng cần lấy (target_quantity)")

    @staticmethod
    def run_device_step(device_runtime, step: DeviceStep, target_quantity) -> dict:
        """Send one delivery command in a request-scoped device session.

        ValueError (preset not encodable under Field 39) propagates to the
        caller before anything is written to the device.
        """
        # Local import: the ``api`` package imports the app, which imports this module.
        from api.serialization import to_primitive
        with device_runtime.device_session() as services:
            if step.name == "load-preset":
                result = services.delivery.set_preset(target_quantity, FIELD_GROSS_PRESET)
            elif step.name == "start":
                # None: keep the preset that load-preset already wrote.
                result = services.delivery.start_delivery(None, FIELD_GROSS_PRESET)
            else:
                result = services.delivery.end_delivery()
        if getattr(result, "state", None) == "UNKNOWN":
            # Never retried automatically; staff must read the device first.
            device_runtime.mark_command_outcome_unknown(getattr(result, "message", f"{step.name} outcome UNKNOWN"))
        return to_primitive(result)

    @staticmethod
    def advance_step(db: Session, session_id: int, step: DeviceStep, current_step: str) -> bool:
        return MeasurementSessionService.set_step(db, session_id, current_step, step.next_step)

    @staticmethod
    def set_step(db: Session, session_id: int, current_step: str, new_step: str) -> bool:
        """Conditional step change, so concurrent requests cannot skip a step."""
        result = db.execute(update(MeasurementSession).where(
            MeasurementSession.id == session_id,
            MeasurementSession.delivery_step == current_step,
        ).values(delivery_step=new_step))
        db.commit()
        return result.rowcount == 1

    # ------------------------------------------------------------- device sync
    @staticmethod
    def read_delivery_status(device_runtime):
        """Read-only: one Get Delivery Status (0x28) in its own device session."""
        with device_runtime.device_session() as services:
            return services.device.get_delivery_status()

    @staticmethod
    def synced_step(current_step: str, status) -> str | None:
        """Step the session should be at given the device's real delivery state.

        Moves forward only, and only on unambiguous evidence:
        - preset loaded and the device reports an active delivery -> STARTED
          (Start ran but was not confirmed in time, or was pressed on the device);
        - started and the device no longer reports an active delivery -> ENDED
          (End ran but was not confirmed in time, or was pressed on the device).
        """
        if current_step == "PRESET_LOADED" and status.delivery_active:
            return "STARTED"
        if current_step == "STARTED" and not status.delivery_active:
            return "ENDED"
        return None

    @staticmethod
    def describe_status(status) -> dict:
        if status.delivery_active and status.flow_active:
            label = "Thiết bị đang xuất, có dòng chảy."
        elif status.delivery_active:
            label = "Thiết bị đang mở lần xuất nhưng không có dòng chảy (tạm dừng hoặc chưa có xung từ đồng hồ)."
        else:
            label = "Thiết bị không có lần xuất nào đang mở."
        return {
            "delivery_active": status.delivery_active, "flow_active": status.flow_active,
            "is_paused": status.is_paused, "transaction_saved": status.transaction_saved,
            "delivery_code": status.delivery_code, "delivery_status": status.delivery_status,
            "label": label,
        }

    # ---------------------------------------------------------------- snapshot
    @staticmethod
    def read_snapshot_payload(device_runtime) -> dict:
        # The runtime context closes LCP before this service returns. The
        # controller starts its persistence transaction only after this call.
        with device_runtime.device_session() as services:
            measured = MeasurementService(services.device).read_measurements()
            fields = measured["fields"]

            def valid_value(key):
                item = fields.get(key, {})
                return item.get("value") if item.get("status") == "OK" else None

            gross = valid_value("gross_quantity")
            net = valid_value("net_quantity")
            flow = valid_value("flow_rate")
            if gross is None or net is None or flow is None:
                raise ValueError("Device response lacks valid gross, net, or flow measurements")
            return {
                "gross_quantity": gross,
                "net_quantity": net,
                "flow_rate": flow,
                "temperature": valid_value("temperature"),
                "quantity_unit": fields["gross_quantity"].get("unit"),
                "temperature_unit": fields.get("temperature", {}).get("unit"),
                "raw_data": _json_primitive(measured),
            }


measurement_session_service = MeasurementSessionService()
