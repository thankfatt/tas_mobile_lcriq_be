"""Request-scoped TCP/LCP sessions and cached, non-connected API state."""

from __future__ import annotations

import copy
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from lcp.exceptions import CommandNotSupportedError, CommandOutcomeUnknownError
from lcp.client import LCPClient
from services.exceptions import (
    DeviceAccessTimeoutError,
    DeviceCommandRejectedError,
    InvalidDeviceResponseError,
)
from services.constants import DEL_CODE_GROSS_PRESET, DEL_CODE_NET_PRESET
from services.delivery_details_service import DeliveryDetailsService
from services.integration import LCRIntegrationServices
from services.measurement_service import QUANTITY_UNITS
from services.status_service import decode_machine_status

from .config import ApiSettings
from .readable import readable_data
from .serialization import to_primitive


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DeviceRuntime:
    """Serialize access to one physical device and never retain its socket.

    A fresh client/service pair exists only inside ``device_session``. The
    runtime retains the most recent decoded snapshot for legacy cache routes,
    but never the client, service, TCP socket, or a background worker.
    """

    def __init__(self, settings: ApiSettings) -> None:
        self.settings = settings
        self._operator_setup_lock = threading.Lock()
        self._operator_setup: dict[str, Any] | None = None
        self._device_access_lock = threading.Lock()
        self._state_lock = threading.RLock()
        self._state: dict[str, Any] = {
            "connection_state": "DISCONNECTED",
            "connected": False,
            "desired_connected": False,
            "last_updated": None,
            "error": None,
            "data_quality": "UNKNOWN",
            "device": None,
            "measurements": None,
            "readable": None,
            "diagnostics": [],
            "stale": True,
            "reconnect_attempts": 0,
            "next_retry_in_seconds": None,
            "last_recovery_at": None,
            "recovery": None,
            "command_outcome_unknown": False,
            "recovery_required": False,
        }

    def startup(self) -> None:
        """No device connection is opened at API startup."""

    def shutdown(self) -> None:
        """No persistent connection or worker exists to stop."""

    def set_operator_setup(self, operator_id: int, order_id: int, operator_code: str, operator_name: str) -> None:
        with self._operator_setup_lock:
            self._operator_setup = {
                "operator_id": operator_id,
                "order_id": order_id,
                "operator_code": operator_code,
                "operator_name": operator_name,
            }

    def get_operator_setup(self) -> dict[str, Any] | None:
        with self._operator_setup_lock:
            return dict(self._operator_setup) if self._operator_setup else None

    def clear_operator_setup(self) -> None:
        with self._operator_setup_lock:
            self._operator_setup = None

    @contextmanager
    def device_session(self) -> Iterator[LCRIntegrationServices]:
        """Acquire the device, connect/synchronize, yield, then always close.

        The bounded lock wait prevents concurrent HTTP requests from opening
        competing LCP sessions in this API process.
        """
        from lcp.client import LCPClient

        acquired = self._device_access_lock.acquire(
            timeout=self.settings.device_access_timeout_seconds
        )
        if not acquired:
            raise DeviceAccessTimeoutError(
                "Hết thời gian chờ lượt truy cập thiết bị; một request khác đang sử dụng LCR.iQ"
            )

        try:
            client = LCPClient(
                self.settings.device_host,
                self.settings.device_port,
                to_node=self.settings.to_node,
                from_node=self.settings.from_node,
                connect_timeout=self.settings.connect_timeout,
                read_timeout=self.settings.read_timeout,
            )
            # A real LCR.iQ can take several seconds (BEGINNING, valve, pump)
            # before Start/End show up in the delivery status: verify for ~10 s.
            services = LCRIntegrationServices(client, verification_attempts=20, verification_interval=0.5)
            self._set_connection_state("CONNECTING", error=None)
            services.connect()
            self._set_connection_state("CONNECTED", error=None, connected=True)
            yield services
        except Exception as exc:
            self._set_connection_state("ERROR", error=f"{type(exc).__name__}: {exc}")
            raise
        finally:
            try:
                if "services" in locals():
                    services.disconnect()
            finally:
                self._set_connection_state("DISCONNECTED", connected=False)
                self._device_access_lock.release()

    def connect(self) -> dict[str, Any]:
        """Compatibility operation: perform one snapshot read, then close."""
        return self.refresh_snapshot_once()

    def disconnect(self) -> dict[str, Any]:
        """Compatibility operation: there is no persistent session to close."""
        self._set_connection_state("DISCONNECTED", connected=False)
        return self.get_status()

    def refresh_snapshot(self) -> dict[str, Any]:
        """Compatibility alias for a request-scoped snapshot read."""
        return self.refresh_snapshot_once()

    def refresh_snapshot_once(self) -> dict[str, Any]:
        try:
            with self.device_session() as services:
                snapshot = self.collect_dashboard_snapshot(services)
                self._publish_snapshot(snapshot)
        except CommandOutcomeUnknownError as exc:
            self.mark_command_outcome_unknown(str(exc))
            result = self.get_status()
            result["session_closed"] = True
            result["timeout"] = True
            return result
        result = self.get_status()
        result["session_closed"] = True
        return result

    def collect_dashboard_snapshot(self, services: LCRIntegrationServices) -> dict[str, Any]:
        """Read dashboard data using the caller's already-open session."""
        diagnostic_start = services.client.exchange_sequence
        identity = None
        identity_warning = None
        try:
            identity = services.device.get_product_identity()
        except Exception as exc:
            identity = None
            identity_warning = str(exc)
        version = None
        try:
            version = services.device.get_version()
        except (DeviceCommandRejectedError, InvalidDeviceResponseError) as exc:
            version = None
            version_warning = str(exc)
        else:
            version_warning = None
        try:
            machine_status = services.device.get_machine_status()
            machine_status_warning = None
        except (CommandNotSupportedError, DeviceCommandRejectedError) as exc:
            machine_status = None
            machine_status_warning = str(exc)
        measurements = services.device.get_measurements()
        delivery_status = measurements.get("delivery_status")
        warnings = list(measurements.get("measurement_warnings", []))
        operational_state = None
        if machine_status is not None:
            decoded_status = decode_machine_status(machine_status)
            operational_state = decoded_status.get("machine_state", {}).get("value")
        preset_summary = None
        current_product = None
        try:
            details = DeliveryDetailsService(services.device).read()["fields"]
            current_product = {
                "product_number": details.get("product_number"),
                "product_type": details.get("product_type"),
            }
        except Exception:
            details = {}
            warnings.append({
                "code": "PRESET_OR_PRODUCT_UNAVAILABLE",
                "message": "Không đọc được preset hoặc mã sản phẩm hiện tại từ thiết bị.",
            })
        quantity_unit = None
        try:
            unit_raw = services.device.get_field(38).raw
            quantity_unit = QUANTITY_UNITS.get(unit_raw[0]) if len(unit_raw) == 1 else None
        except Exception:
            warnings.append({
                "code": "QUANTITY_UNIT_UNAVAILABLE",
                "message": "Không xác định được đơn vị thể tích từ thiết bị.",
            })
        if details:
            code = delivery_status.delivery_code if delivery_status is not None else None
            gross_active = bool(code is not None and code & DEL_CODE_GROSS_PRESET)
            net_active = bool(code is not None and code & DEL_CODE_NET_PRESET)
            selected_preset = "gross_preset" if gross_active and not net_active else "net_preset" if net_active and not gross_active else None
            preset_field = details.get(selected_preset) if selected_preset else None
            preset_summary = {
                "type": "GROSS" if selected_preset == "gross_preset" else "NET" if selected_preset == "net_preset" else None,
                "value": preset_field.get("value") if preset_field else None,
                "gross_value": (details.get("gross_preset") or {}).get("value"),
                "net_value": (details.get("net_preset") or {}).get("value"),
                "unit": quantity_unit,
                "status": "OK" if preset_field and preset_field.get("status") == "OK" and quantity_unit else "UNKNOWN",
            }
        try:
            latest_transaction = services.transactions.get_last_delivery_details()
        except Exception:
            latest_transaction = None
            warnings.append({
                "code": "LATEST_TRANSACTION_UNAVAILABLE",
                "message": "Không đọc được thông tin transaction gần nhất từ thiết bị.",
            })
        if machine_status_warning:
            warnings.append({
                "code": "MACHINE_STATUS_UNAVAILABLE",
                "message": machine_status_warning,
            })
        if identity_warning:
            warnings.append({
                "code": "DEVICE_IDENTITY_UNAVAILABLE",
                "message": identity_warning,
            })
        if version_warning:
            warnings.append({
                "code": "FIRMWARE_VERSION_UNAVAILABLE",
                "message": version_warning,
            })
        return {
            "identity": identity,
            "firmware": version,
            "machine_status": machine_status,
            "operational_state": operational_state,
            "measurements": measurements,
            "preset_summary": preset_summary,
            "current_product": current_product,
            "delivery_status": delivery_status,
            "latest_transaction": latest_transaction,
            "warnings": warnings,
            "diagnostics": services.client.get_exchanges(diagnostic_start),
        }

    def get_status(self) -> dict[str, Any]:
        with self._state_lock:
            result = copy.deepcopy(self._state)
        updated_at = result.get("last_updated")
        stale = True
        if updated_at:
            try:
                updated = datetime.fromisoformat(updated_at)
                stale = (datetime.now(timezone.utc) - updated).total_seconds() > self.settings.stale_after_seconds
            except (TypeError, ValueError):
                stale = True
        result["desired_connected"] = False
        result["stale"] = stale
        return result

    def mark_command_outcome_unknown(self, message: str) -> None:
        """Record uncertainty; never retry the business command automatically."""
        with self._state_lock:
            self._state.update({
                "command_outcome_unknown": True,
                "recovery_required": True,
                "connection_state": "DISCONNECTED",
                "connected": False,
                "desired_connected": False,
                "error": message,
                "stale": True,
            })

    def _publish_snapshot(self, snapshot: dict[str, Any]) -> None:
        measurements = to_primitive(snapshot["measurements"])
        delivery = to_primitive(snapshot.get("delivery_status"))
        if isinstance(delivery, dict):
            delivery["status_word"] = delivery.get("delivery_status")
            delivery["code_word"] = delivery.get("delivery_code")
        device = {
            "identity": to_primitive(snapshot["identity"]),
            "version": to_primitive(snapshot["firmware"]),
            "machine_status": to_primitive(snapshot["machine_status"]),
            "flow_rate": measurements.get("flow_rate"),
            "gross_volume": measurements.get("gross_volume"),
            "net_volume": measurements.get("net_volume"),
            "temperature": measurements.get("temperature"),
            "delivery_status": delivery,
            "recent_transactions": [],
            "last_transaction": None,
        }
        readable = {
            "identity": readable_data(to_primitive(snapshot["identity"])),
            "firmware": readable_data(to_primitive(snapshot["firmware"])),
            "machine_status": readable_data(to_primitive(snapshot["machine_status"])),
            "measurements": readable_data(measurements),
        }
        with self._state_lock:
            self._state.update({
                "last_updated": _utc_now(),
                "error": None,
                "data_quality": "PARTIAL" if snapshot.get("warnings") else "COMPLETE",
                "device": device,
                "measurements": measurements,
                "readable": readable,
                "diagnostics": snapshot.get("diagnostics", []),
                "warnings": snapshot.get("warnings", []),
                "stale": False,
            })

    def _set_connection_state(self, state: str, *, error: str | None = None, connected: bool = False) -> None:
        with self._state_lock:
            self._state.update({
                "connection_state": state,
                "connected": connected,
                "desired_connected": False,
                "error": error,
            })
