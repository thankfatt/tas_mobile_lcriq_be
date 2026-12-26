"""FastAPI application cho LCR.iQ Integration System."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import Any, Literal
from types import SimpleNamespace

from fastapi import APIRouter, FastAPI, Request
from fastapi import Depends
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.exceptions import HTTPException as FastAPIHTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from lcp.exceptions import (
    CommandOutcomeUnknownError,
    DeviceBusyError,
    LCPConnectionError,
    LCPTimeoutError,
    PendingRequestError,
)
from services.exceptions import (
    DeliveryPreconditionError,
    DeviceCommandRejectedError,
    DeviceNotConnectedError,
    DeviceAccessTimeoutError,
    InvalidDeviceResponseError,
    TransactionChangedError,
)
from services.measurement_service import MeasurementService
from services.delivery_details_service import DeliveryDetailsService
from services.master_data_service import master_data_service

from .config import ApiSettings
from security.jwt import require_roles
from .runtime import DeviceRuntime
from .schemas import PresetRequest, ProductCodeRequest, ProductIdRequest, StartDeliveryRequest
from schemas.entities import RfidScanPayload
from entities import Device, Driver, DriverHistory, Operator, OperatorOrder, Record
from .serialization import to_primitive
from .errors import error_response
from .readable import (
    decode_field_type,
    decode_field_value,
    decode_return_code,
    field_identity,
    readable_data,
    readable_field,
)
from controllers.auth_controller import router as auth_router
from database.connection import get_engine
from database.session import get_session_factory
from controllers.database_controller import router as database_router

logger = logging.getLogger(__name__)

NAMED_READ_FIELDS = {
    "gross-qty": 2,
    "net-qty": 3,
    "gross-count": 44,
    "net-count": 45,
    "shift-gross": 13,
    "shift-net": 14,
    "gross-total": 17,
    "net-total": 18,
}
NamedReadFieldKey = Literal[
    "gross-qty", "net-qty", "gross-count", "net-count",
    "shift-gross", "shift-net", "gross-total", "net-total",
]


HTTP_ERROR_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    502: "BAD_GATEWAY",
    503: "SERVICE_UNAVAILABLE",
}


def _parse_record_datetime(value: str | None, fallback: datetime) -> datetime:
    if not value:
        return fallback
    text = value.strip()
    if not text:
        return fallback
    normalized = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        parsed = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%m/%d/%Y %H:%M:%S"):
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        return fallback
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _read_completed_latest_details(services, attempts: int = 10, interval: float = 0.5):
    last_error = None
    for attempt in range(attempts):
        try:
            latest = services.transactions.get_last_delivery_details()
            if latest is not None and latest.sale_number is not None and latest.gross_quantity is not None:
                return SimpleNamespace(
                    sale_number=latest.sale_number,
                    product_number=(latest.product_number + 1)
                    if latest.product_number is not None and 0 <= latest.product_number <= 15
                    else latest.product_number,
                    start_time=latest.start_time,
                    finish_time=latest.finish_time,
                    gross_quantity=latest.gross_quantity,
                    net_quantity=latest.net_quantity,
                )
        except Exception as exc:
            last_error = exc
        try:
            latest = services.transactions.get_oldest_transaction()
            if latest is not None and latest.sale_number is not None:
                gross = latest.gross_volume
                net = latest.net_volume
                if gross is not None:
                    return SimpleNamespace(
                        sale_number=latest.sale_number,
                        product_number=(latest.product + 1) if 0 <= latest.product <= 15 else latest.product,
                        start_time=latest.date_time or None,
                        finish_time=None,
                        gross_quantity=gross,
                        net_quantity=net,
                    )
        except Exception as exc:
            last_error = exc
        if attempt + 1 < attempts:
            import time
            time.sleep(interval)
    if last_error is not None:
        raise last_error
    raise InvalidDeviceResponseError(
        "Không đọc được transaction mới nhất sau khi thiết bị báo delivery đã hoàn thành"
    )


def _persist_operator_record(
    db_session_factory,
    device_runtime,
    latest,
) -> dict[str, Any] | None:
    setup = device_runtime.get_operator_setup()
    if setup is None:
        return None
    if latest is None or latest.sale_number is None:
        return None

    gross = latest.gross_quantity
    net = latest.net_quantity
    if gross is None:
        return None
    gross = gross.quantize(Decimal("0.001"))
    net = (net or Decimal("0")).quantize(Decimal("0.001"))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    start_time = _parse_record_datetime(latest.start_time, now)
    finish_time = (
        _parse_record_datetime(latest.finish_time, now)
        if latest.finish_time
        else None
    )
    product_number = int(latest.product_number or 0)
    raw_payload = to_primitive(latest)
    if not isinstance(raw_payload, dict):
        raw_payload = {
            "sale_number": getattr(latest, "sale_number", None),
            "product_number": getattr(latest, "product_number", None),
            "start_time": getattr(latest, "start_time", None),
            "finish_time": getattr(latest, "finish_time", None),
            "gross_quantity": format(gross, "f"),
            "net_quantity": format(net, "f"),
        }

    db: Session = db_session_factory()
    try:
        existing = db.scalar(
            select(Record).where(
                Record.operator_id == setup["operator_id"],
                Record.sale_number == int(latest.sale_number),
            )
        )
        if existing is not None:
            if hasattr(device_runtime, "clear_operator_setup"):
                device_runtime.clear_operator_setup()
            return master_data_service.serialize(existing)

        active_device_ids = db.scalars(
            select(Device.id).where(Device.is_active.is_(True)).limit(2)
        ).all()
        device_id = active_device_ids[0] if len(active_device_ids) == 1 else None
        record = Record(
            operator_id=setup["operator_id"],
            order_id=setup["order_id"],
            device_id=device_id,
            operator_code=setup["operator_code"],
            operator_name=setup["operator_name"],
            sale_number=int(latest.sale_number),
            product_number=product_number,
            start_time=start_time,
            finish_time=finish_time,
            gross_quantity=gross,
            net_quantity=net,
            raw_payload=raw_payload,
            recorded_at=now,
        )
        db.add(record)

        order = db.get(OperatorOrder, setup["order_id"])
        if order is not None:
            if order.available_amount is not None:
                available = Decimal(str(order.available_amount))
                order.available_amount = max(available - gross, Decimal("0")).quantize(Decimal("0.001"))
            if order.total_amount is not None:
                total = Decimal(str(order.total_amount))
                order.total_amount = max(total - gross, Decimal("0")).quantize(Decimal("0.001"))
            if order.available_amount is not None and Decimal(str(order.available_amount)) <= 0:
                order.status = "COMPLETED"
        db.commit()
        db.refresh(record)
        if hasattr(device_runtime, "clear_operator_setup"):
            device_runtime.clear_operator_setup()
        return master_data_service.serialize(record)
    finally:
        db.close()

# Kept under the historical name; tests and handlers import ``_error``.
_error = error_response


def create_app(
    runtime: DeviceRuntime | None = None,
    settings: ApiSettings | None = None,
    db_engine=None,
    db_session_factory=None,
) -> FastAPI:
    """Tạo FastAPI application; có thể inject runtime để integration-test.

    Trong Java/Spring Boot, hàm này gần với cấu hình Application Context:
    khởi tạo singleton DeviceRuntime và đăng ký các HTTP route.
    """
    app_settings = settings or ApiSettings.from_env()
    device_runtime = runtime or DeviceRuntime(app_settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        device_runtime.startup()
        try:
            yield
        finally:
            device_runtime.shutdown()
            app.state.db_engine.dispose()

    app = FastAPI(
        title="LCR.iQ Integration API",
        version="1.0.0",
        description="REST API kết nối ReactJS với thiết bị LCR.iQ qua TCP/LCP.",
        lifespan=lifespan,
        openapi_tags=[
            {"name": "Authentication", "description": "Sign in for a JWT. Use the Swagger **Authorize** button. Public login; `/me` requires a token."},
            {"name": "System", "description": "Public API liveness and system health."},
            {"name": "User Administration", "description": "ADMIN only. User creation, role/status changes and account lookup."},
            {"name": "Drivers Management", "description": "ADMIN manages records; ADMIN and OPERATOR can read them."},
            {"name": "Vehicles Management", "description": "ADMIN manages records; ADMIN and OPERATOR can read them."},
            {"name": "Devices Management", "description": "ADMIN manages records; ADMIN and OPERATOR can read them. DB device settings do not change active LCP configuration."},
            {"name": "Trip Registration", "description": "DISPATCHER books a trip (REGISTERED); OPERATOR accepts it and drives preset/start/end on the device."},
            {"name": "Measurement Operations", "description": "ADMIN and OPERATOR. OPERATOR access is limited to sessions they created."},
            {"name": "Device Operations", "description": "Authenticated ADMIN and OPERATOR device reads."},
            {"name": "Device Control", "description": "ADMIN only. Preset, start, stop and end commands can affect physical equipment."},
        ],
    )
    app.state.device_runtime = device_runtime
    app.state.settings = app_settings
    # Engine construction is lazy with respect to network I/O; MySQL is not
    # contacted until a database-backed request executes.
    app.state.db_engine = db_engine or get_engine()
    app.state.db_session_factory = db_session_factory or get_session_factory()
    app.include_router(auth_router)
    app.include_router(database_router)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(app_settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_: Request, exc: RequestValidationError):
        return _error("VALIDATION_ERROR", "Dữ liệu request không hợp lệ", 422, jsonable_encoder(exc.errors()))

    @app.exception_handler(FastAPIHTTPException)
    async def http_exception_handler(_: Request, exc: FastAPIHTTPException):
        code = HTTP_ERROR_CODES.get(exc.status_code, "REQUEST_REJECTED")
        response = _error(code, str(exc.detail), exc.status_code)
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(LCPTimeoutError)
    async def lcp_timeout_handler(_: Request, exc: LCPTimeoutError):
        return _error("DEVICE_TIMEOUT", str(exc), 504)

    @app.exception_handler(LCPConnectionError)
    async def lcp_connection_handler(_: Request, exc: LCPConnectionError):
        return _error("DEVICE_CONNECTION_ERROR", str(exc), 503)

    @app.exception_handler(CommandOutcomeUnknownError)
    async def unknown_command_handler(_: Request, exc: CommandOutcomeUnknownError):
        # Ghi nhận kết quả command chưa rõ; không retry command gốc.
        device_runtime.mark_command_outcome_unknown(str(exc))
        return _error("COMMAND_OUTCOME_UNKNOWN", str(exc), 409)

    @app.exception_handler(DeviceBusyError)
    async def busy_handler(_: Request, exc: DeviceBusyError):
        return _error("DEVICE_BUSY", str(exc), 409)

    @app.exception_handler(PendingRequestError)
    async def pending_handler(_: Request, exc: PendingRequestError):
        return _error("PENDING_DEVICE_REQUEST", str(exc), 409)

    @app.exception_handler(DeviceNotConnectedError)
    async def not_connected_handler(_: Request, exc: DeviceNotConnectedError):
        return _error("DEVICE_NOT_CONNECTED", str(exc), 503)

    @app.exception_handler(DeviceAccessTimeoutError)
    async def device_access_timeout_handler(_: Request, exc: DeviceAccessTimeoutError):
        return _error("DEVICE_ACCESS_TIMEOUT", str(exc), 503)

    @app.exception_handler(DeliveryPreconditionError)
    async def precondition_handler(_: Request, exc: DeliveryPreconditionError):
        return _error("DELIVERY_PRECONDITION_FAILED", str(exc), 409)

    @app.exception_handler(TransactionChangedError)
    async def transaction_changed_handler(_: Request, exc: TransactionChangedError):
        return _error("TRANSACTION_CHANGED", str(exc), 409)

    @app.exception_handler(DeviceCommandRejectedError)
    async def command_rejected_handler(_: Request, exc: DeviceCommandRejectedError):
        details = {"message_id": exc.message_id, "return_code": exc.return_code,
                   "return_code_decoded": decode_return_code(exc.return_code),
                   "diagnostics": exc.diagnostics}
        return _error("DEVICE_COMMAND_REJECTED", str(exc), 422, details)

    @app.exception_handler(InvalidDeviceResponseError)
    async def invalid_device_response_handler(_: Request, exc: InvalidDeviceResponseError):
        return _error("INVALID_DEVICE_RESPONSE", str(exc), 502)

    @app.exception_handler(Exception)
    async def unexpected_exception_handler(_: Request, exc: Exception):
        logger.exception("Unhandled API exception", exc_info=exc)
        return _error("INTERNAL_SERVER_ERROR", "Backend gặp lỗi nội bộ", 500)

    router = APIRouter(tags=["Device Operations"])
    public_router = APIRouter(tags=["System"])

    def read_result(services: Any, data: Any, after_sequence: int) -> dict[str, Any]:
        primitive = to_primitive(data)
        return {"success": True, "data": primitive,
                "readable": readable_data(primitive),
                "diagnostics": services.client.get_exchanges(after_sequence),
                "session_closed": True}

    def read_field_result(services: Any, field_number: int, after_sequence: int) -> dict[str, Any]:
        value = (
            services.device.get_field(field_number)
            if field_number <= 255
            else services.device.get_extended_field(field_number)
        )
        volume_decimals = None
        scale_error = None
        if field_number in {2, 3, 13, 14}:
            try:
                # VOLUME uses Field 39's implied decimal count in the project docs.
                volume_decimals = services.device.get_volume_decimals()
            except (DeviceCommandRejectedError, InvalidDeviceResponseError) as exc:
                # Preserve the raw target field if its optional scaling field
                # is rejected; do not hide transport/protocol failures.
                return_code = getattr(exc, "return_code", None)
                scale_error = {
                    "field_number": 39,
                    "return_code": return_code,
                    "return_code_hex": f"0x{return_code:02X}" if isinstance(return_code, int) and return_code >= 0 else None,
                    "message": str(exc),
                    "diagnostics": getattr(exc, "diagnostics", None),
                }
        decoded_value = decode_field_value(
            field_number,
            value.raw,
            volume_decimals=volume_decimals,
        )
        if scale_error is not None:
            decoded_value["scale_error"] = scale_error
        return {
            "success": True,
            "data": to_primitive(value),
            "decoded_value": decoded_value,
            "readable": {
                **readable_field(field_number, value.raw),
                "decoded_value": decoded_value,
                "return_code": decode_return_code(value.return_code),
                "device_status": {
                    "value": value.device_status,
                    "hex": f"0x{value.device_status:02X}",
                    "label_vi": "UNKNOWN",
                },
            },
            "diagnostics": services.client.get_exchanges(after_sequence),
            "session_closed": True,
        }

    def read_named_field(field_number: int) -> dict[str, Any]:
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            return read_field_result(services, field_number, start)

    @public_router.get("/health")
    def health() -> dict[str, Any]:
        return {"success": True, "api": "UP", "device": device_runtime.get_status()["connection_state"]}

    @public_router.post("/api/rfid/scan", summary="Xử lý quét thẻ RFID tài xế", tags=["RFID"])
    def scan_rfid(payload: RfidScanPayload) -> dict[str, Any]:
        epc = payload.epc.strip().upper()
        db: Session = app.state.db_session_factory()
        try:
            if payload.isOperator:
                operator = db.scalar(
                    select(Operator).where(func.upper(func.trim(Operator.operator_code)) == epc)
                )
                if operator is None:
                    raise FastAPIHTTPException(
                        404,
                        f"Không tìm thấy Operator có mã RFID/operator_code: {epc}",
                    )
                if not operator.is_active:
                    raise FastAPIHTTPException(409, "Operator đang bị vô hiệu hóa")

                order = db.scalar(
                    select(OperatorOrder)
                    .where(OperatorOrder.operator_id == operator.id)
                    .order_by(OperatorOrder.id.desc())
                )
                if order is None:
                    raise FastAPIHTTPException(
                        404,
                        f"Operator {operator.operator_code} chưa có operator_order",
                    )

                setup: dict[str, Any] = {
                    "preset": None,
                    "product_id": None,
                    "product_code": None,
                }
                try:
                    with device_runtime.device_session() as services:
                        if order.preset_amount is not None:
                            preset_result = services.delivery.set_preset(order.preset_amount, 5)
                            setup["preset"] = to_primitive(preset_result)
                        if order.product_id is not None:
                            product_id_result = services.device.set_product_number(
                                int(order.product_id),
                            )
                            setup["product_id"] = {
                                "value": order.product_id,
                                "field_value": int(order.product_id) - 1,
                                "return_code": product_id_result.return_code,
                                "device_status": product_id_result.device_status,
                            }
                        if order.product_code:
                            product_code = order.product_code.strip()
                            encoded = product_code.encode("utf-8")
                            if len(encoded) > 15:
                                raise FastAPIHTTPException(
                                    422,
                                    "product_code trong operator_order vượt quá 15 byte UTF-8",
                                )
                            product_code_result = services.device.set_field(
                                1,
                                encoded + b"\x00",
                            )
                            setup["product_code"] = {
                                "value": product_code,
                                "return_code": product_code_result.return_code,
                                "device_status": product_code_result.device_status,
                            }
                except FastAPIHTTPException:
                    raise
                except (
                    LCPConnectionError,
                    LCPTimeoutError,
                    DeviceNotConnectedError,
                    DeviceAccessTimeoutError,
                    DeviceCommandRejectedError,
                    InvalidDeviceResponseError,
                ):
                    raise
                except Exception as exc:
                    logger.exception(
                        "Không thể cấu hình thiết bị LCR.iQ cho Operator EPC=%s",
                        epc,
                    )
                    raise FastAPIHTTPException(
                        503,
                        f"Không thể cấu hình thiết bị LCR.iQ: {exc}",
                    ) from exc

                device_runtime.set_operator_setup(
                    operator.id,
                    order.id,
                    operator.operator_code,
                    operator.full_name,
                )

                return {
                    "success": True,
                    "action": "OPERATOR_SETUP",
                    "device": {
                        "deviceId": payload.deviceId,
                        "reader": payload.reader,
                        "antenna": payload.antenna,
                        "rssi": payload.rssi,
                    },
                    "operator": master_data_service.serialize(operator),
                    "operator_order": master_data_service.serialize(order),
                    "setup": setup,
                }

            driver = db.scalar(
                select(Driver).where(func.upper(func.trim(Driver.driver_code)) == epc)
            )
            if driver is None:
                raise FastAPIHTTPException(
                    404,
                    f"Không tìm thấy tài xế có mã RFID/driver_code: {epc}",
                )

            scan_time = payload.timestamp or datetime.now(timezone.utc)
            if scan_time.tzinfo is not None:
                scan_time = scan_time.astimezone(timezone.utc).replace(tzinfo=None)

            open_history = db.scalar(
                select(DriverHistory)
                .where(DriverHistory.driver_id == driver.driver_code, DriverHistory.status == "IN")
                .order_by(DriverHistory.check_in_time.desc(), DriverHistory.id.desc())
            )
            if open_history is not None:
                if scan_time < open_history.check_in_time:
                    raise FastAPIHTTPException(422, "Thời gian quét ra kho không được trước thời gian quét vào kho")
                open_history.check_out_time = scan_time
                open_history.status = "OUT"
                open_history.rfid_epc = epc
                open_history.note = "Quét thẻ RFID: ra kho"
                if db.bind.dialect.name == "sqlite":
                    open_history.duration_minutes = max(
                        0,
                        int((scan_time - open_history.check_in_time).total_seconds() // 60),
                    )
                db.commit()
                db.refresh(open_history)
                action = "OUT"
                history = open_history
            else:
                history = DriverHistory(
                    driver_id=driver.driver_code,
                    rfid_epc=epc,
                    check_in_time=scan_time,
                    status="IN",
                    note="Quét thẻ RFID: vào kho",
                )
                db.add(history)
                db.commit()
                db.refresh(history)
                action = "IN"

            return {
                "success": True,
                "action": action,
                "device": {
                    "deviceId": payload.deviceId,
                    "reader": payload.reader,
                    "antenna": payload.antenna,
                    "rssi": payload.rssi,
                },
                "driver": master_data_service.serialize(driver),
                "history": master_data_service.serialize(history),
            }
        finally:
            db.close()

    @router.get("/api/status")
    @router.get("/api/data", include_in_schema=False)
    def get_status() -> dict[str, Any]:
        """Endpoint cũ được giữ để ReactJS tiếp tục đọc status/data."""
        return device_runtime.get_status()

    @router.get("/api/connection")
    def get_connection_status() -> dict[str, Any]:
        status = device_runtime.get_status()
        measurements = status.get("measurements") or {}
        return {
            "connection_state": status["connection_state"],
            "connected": status["connected"],
            "data_quality": status.get("data_quality", "UNKNOWN"),
            "measurement_warnings": measurements.get("measurement_warnings", []),
            "last_updated": status["last_updated"],
            "stale": status["stale"],
            "error": status["error"],
        }

    @router.post("/api/connect")
    @router.get("/api/connect", include_in_schema=False)
    def connect_device() -> dict[str, Any]:
        """POST là chuẩn; GET được giữ tạm như alias tương thích frontend cũ."""
        return {**device_runtime.connect(), "message": "Đã đọc snapshot trong một session và đóng kết nối"}

    @router.post("/api/disconnect")
    @router.get("/api/disconnect", include_in_schema=False)
    def disconnect_device() -> dict[str, Any]:
        return {**device_runtime.disconnect(), "message": "Không có kết nối nền đang được giữ"}

    @router.post("/api/monitor/refresh")
    def refresh_device_snapshot() -> dict[str, Any]:
        return device_runtime.refresh_snapshot_once()

    @router.get("/api/v1/dashboard", summary="Get showcase dashboard data", tags=["Device Operations"])
    @router.get("/api/v1/device/snapshot", include_in_schema=False)
    def get_dashboard_snapshot() -> dict[str, Any]:
        """Read all dashboard data in one request-scoped LCP session."""
        try:
            with device_runtime.device_session() as services:
                snapshot = device_runtime.collect_dashboard_snapshot(services)
                device_runtime._publish_snapshot(snapshot)
        except (
            PendingRequestError,
            DeviceBusyError,
            CommandOutcomeUnknownError,
            LCPTimeoutError,
        ) as exc:
            return {
                "success": True,
                "data": {
                    "device": {},
                    "status": {
                        "connection_state": "BUSY",
                        "machine_status": {},
                        "operational_state": None,
                        "data_quality": "PARTIAL",
                        "stale": True,
                    },
                    "measurements": {},
                    "delivery": {"delivery_status": {}, "latest_transaction": None},
                },
                "meta": {
                    "timestamp": datetime.now(timezone(timedelta(hours=7))).isoformat(),
                    "warnings": [{"code": "DEVICE_PENDING_REQUEST", "message": str(exc)}],
                },
            }
        source_measurements = snapshot.get("measurements") or {}

        def measurement(value):
            return {
                "value": to_primitive(value),
                "unit": None,
                "status": "OK" if value is not None else "UNKNOWN",
            }

        machine = to_primitive(snapshot.get("machine_status"))
        delivery_status = to_primitive(snapshot.get("delivery_status"))
        runtime_status = device_runtime.get_status()
        warnings = to_primitive(snapshot.get("warnings", []))
        quality = "PARTIAL" if warnings else "GOOD"
        measurements = {
            "gross_quantity": measurement(source_measurements.get("gross_volume")),
            "net_quantity": measurement(source_measurements.get("net_volume")),
            "flow_rate": measurement(source_measurements.get("flow_rate")),
            "temperature": measurement(source_measurements.get("temperature")),
        }
        return {
            "success": True,
            "data": {
                "device": {
                    "identity": to_primitive(snapshot.get("identity")) or {},
                    "firmware": to_primitive(snapshot.get("firmware")) or {},
                },
                "status": {
                    "connection_state": runtime_status.get("connection_state", "DISCONNECTED"),
                    "machine_status": machine or {},
                    "operational_state": snapshot.get("operational_state"),
                    "data_quality": quality,
                    "stale": False,
                },
                "measurements": {
                    **measurements,
                    "preset": to_primitive(snapshot.get("preset_summary")),
                    "current_product": to_primitive(snapshot.get("current_product")),
                },
                "delivery": {"delivery_status": delivery_status or {},
                              "latest_transaction": to_primitive(snapshot.get("latest_transaction"))},
            },
            "meta": {
                "timestamp": datetime.now(timezone(timedelta(hours=7))).isoformat(),
                "warnings": warnings,
            },
        }

    @router.get("/api/device/identity")
    def get_device_identity() -> dict[str, Any]:
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            return read_result(services, services.device.get_product_identity(), start)

    @router.get("/api/device/version")
    def get_device_version() -> dict[str, Any]:
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            return read_result(services, services.device.get_version(), start)

    @router.get("/api/device/values/gross-qty", summary="Đọc GrossQty (Field 2)")
    def get_gross_qty() -> dict[str, Any]:
        return read_named_field(2)

    @router.get("/api/device/values/net-qty", summary="Đọc NetQty (Field 3)")
    def get_net_qty() -> dict[str, Any]:
        return read_named_field(3)

    @router.get("/api/device/values/gross-count", summary="Đọc GrossCount (Field 44)")
    def get_gross_count() -> dict[str, Any]:
        return read_named_field(44)

    @router.get("/api/device/values/net-count", summary="Đọc NetCount (Field 45)")
    def get_net_count() -> dict[str, Any]:
        return read_named_field(45)

    @router.get("/api/device/values/shift-gross", summary="Đọc ShiftGross (Field 13)")
    def get_shift_gross() -> dict[str, Any]:
        return read_named_field(13)

    @router.get("/api/device/values/shift-net", summary="Đọc ShiftNet (Field 14)")
    def get_shift_net() -> dict[str, Any]:
        return read_named_field(14)

    @router.get("/api/device/values/gross-total", summary="Đọc GrossTotal (Field 17)")
    def get_gross_total() -> dict[str, Any]:
        return read_named_field(17)

    @router.get("/api/device/values/net-total", summary="Đọc NetTotal (Field 18)")
    def get_net_total() -> dict[str, Any]:
        return read_named_field(18)

    @router.get("/api/device/values/{field_key}", include_in_schema=False)
    def get_named_device_field(field_key: NamedReadFieldKey) -> Any:
        """Read one allowlisted field; VOLUME fields also read Field 39 for scaling."""
        field_number = NAMED_READ_FIELDS[field_key]
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            return read_field_result(services, field_number, start)

    @router.get("/api/device/fields/{field_number}", include_in_schema=False)
    def get_device_field(field_number: int) -> Any:
        """Read one field using 0x20 (or 0x40 for extended field numbers)."""
        if not 0 <= field_number <= 65535:
            return _error("INVALID_FIELD_NUMBER", "field_number phải nằm trong khoảng 0..65535", 422)
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            return read_field_result(services, field_number, start)

    @router.get("/api/device/field-parameters")
    def get_field_parameters() -> dict[str, Any]:
        """Discover read-only LCR.iQ field metadata via message 0x7A."""
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            catalog = services.device.discover_lcr_iq_field_parameters()
            fields = [
                {"field_number": i, "field_type": catalog.field_types[i],
                 "width": catalog.field_widths[i], "edit_security_level": catalog.edit_security_levels[i],
                 **field_identity(i)}
                for i in range(catalog.field_count)
            ]
            return {
                "success": True,
                "message_id": "0x7A",
                "field_count": catalog.field_count,
                "complete": catalog.complete,
                "blocks_read": catalog.blocks_read,
                "fields": fields,
                "field_metadata_readable": [
                    {"field_number": f["field_number"], "field_name": f["field_name"],
                     "field_label_vi": f["label_vi"], "field_type": decode_field_type(f["field_type"]),
                     "width": f["width"], "edit_security_level": f["edit_security_level"]}
                    for f in fields
                ],
                "diagnostics": services.client.get_exchanges(start),
                "session_closed": True,
            }

    @router.get("/api/device/measurements")
    def get_measurements() -> dict[str, Any]:
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            return read_result(services, services.device.get_measurements(), start)

    @router.get("/api/v1/device/measurements", summary="Read documented measurements")
    def get_measurements_v1() -> dict[str, Any]:
        """Read supported measurement fields through one request-scoped session."""
        with device_runtime.device_session() as services:
            result = MeasurementService(services.device).read_measurements()
        return {
            "success": True,
            "data": to_primitive(result["fields"]),
            "meta": {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data_quality": result["data_quality"],
                "warnings": to_primitive(result["warnings"]),
                "session_closed": True,
            },
        }

    @router.get("/api/v1/device/delivery-details", summary="Read documented delivery details")
    def get_delivery_details() -> dict[str, Any]:
        with device_runtime.device_session() as services:
            result = DeliveryDetailsService(services.device).read()
        return {"success": True, "data": to_primitive(result["fields"]), "meta": {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data_quality": result["data_quality"], "warnings": result["warnings"],
            "session_closed": True,
        }}

    @router.post("/api/v1/device/product-id", tags=["Device Control"], dependencies=[Depends(require_roles("ADMIN"))])
    @router.post("/api/device/product-id", include_in_schema=False, dependencies=[Depends(require_roles("ADMIN"))])
    def set_product_id(payload: ProductIdRequest) -> dict[str, Any]:
        """Set LCP Field 0 (ProductNumber_DL): product_id 1..16 -> Field 0..15."""
        with device_runtime.device_session() as services:
            result = services.device.set_product_number(payload.product_id)
        return {
            "success": True,
            "field_number": 0,
            "field_name": "ProductNumber_DL",
            "product_id": payload.product_id,
            "field_value": payload.product_id - 1,
            "return_code": result.return_code,
            "device_status": result.device_status,
        }

    @router.post("/api/v1/device/product-code", tags=["Device Control"], dependencies=[Depends(require_roles("ADMIN"))])
    @router.post("/api/device/product-code", include_in_schema=False, dependencies=[Depends(require_roles("ADMIN"))])
    def set_product_code(payload: ProductCodeRequest) -> dict[str, Any]:
        """Set LCP Field 1 (ProductCode_DL) bằng message 0x21.

        Field 1 là TEXT/ASCIIZ theo Revision L. Giá trị được gửi bằng UTF-8
        kèm byte NUL kết thúc.
        """
        value = payload.product_code.encode("utf-8")
        if len(value) > 15:
            raise FastAPIHTTPException(
                422,
                "Product code phải không vượt quá 15 byte UTF-8",
            )
        with device_runtime.device_session() as services:
            result = services.device.set_field(1, value + b"\x00")
        return {
            "success": True,
            "field_number": 1,
            "field_name": "ProductCode_DL",
            "product_code": payload.product_code,
            "return_code": result.return_code,
            "device_status": result.device_status,
        }

    @router.post("/api/delivery/preset", tags=["Device Control"], dependencies=[Depends(require_roles("ADMIN"))])
    def set_delivery_preset(payload: PresetRequest) -> Any:
        try:
            with device_runtime.device_session() as services:
                result = services.delivery.set_preset(payload.value, payload.field_number)
        except ValueError as exc:
            # Raised while encoding the preset against Field 39, before any
            # write is sent: too many decimals or outside signed 32-bit range.
            return _error("INVALID_PRESET_VALUE", str(exc), 422)
        if getattr(result, "state", None) == "UNKNOWN":
            device_runtime.mark_command_outcome_unknown(getattr(result, "message", "Preset command outcome UNKNOWN"))
        body = to_primitive(result)
        body["delivery_state"] = body["state"]
        return body

    @router.post("/api/delivery/start", tags=["Device Control"], dependencies=[Depends(require_roles("ADMIN"))])
    @router.post("/api/start", include_in_schema=False, dependencies=[Depends(require_roles("ADMIN"))])
    def start_delivery(payload: StartDeliveryRequest) -> Any:
        try:
            with device_runtime.device_session() as services:
                result = services.delivery.start_delivery(payload.effective_preset, payload.preset_field)
        except ValueError as exc:
            # Preset encoding failed before the preset write or Start was sent.
            return _error("INVALID_PRESET_VALUE", str(exc), 422)
        if getattr(result, "state", None) == "UNKNOWN":
            device_runtime.mark_command_outcome_unknown(getattr(result, "message", "Start command outcome UNKNOWN"))
        body = to_primitive(result)
        body["delivery_state"] = body["state"]
        return body

    @router.post("/api/delivery/stop", tags=["Device Control"], dependencies=[Depends(require_roles("ADMIN"))])
    @router.post("/api/stop", include_in_schema=False, dependencies=[Depends(require_roles("ADMIN"))])
    def stop_delivery() -> dict[str, Any]:
        with device_runtime.device_session() as services:
            result = services.delivery.stop_delivery()
        if getattr(result, "state", None) == "UNKNOWN":
            device_runtime.mark_command_outcome_unknown(getattr(result, "message", "Stop command outcome UNKNOWN"))
        body = to_primitive(result)
        body["delivery_state"] = body["state"]
        return body

    @router.post("/api/delivery/end", tags=["Device Control"], dependencies=[Depends(require_roles("ADMIN"))])
    @router.post("/api/end", include_in_schema=False, dependencies=[Depends(require_roles("ADMIN"))])
    def end_delivery() -> dict[str, Any]:
        with device_runtime.device_session() as services:
            result = services.delivery.end_delivery()
            operator_record = None
            record_error = None
            if getattr(result, "state", None) == "COMPLETED":
                try:
                    latest = _read_completed_latest_details(services)
                    operator_record = _persist_operator_record(
                        app.state.db_session_factory,
                        device_runtime,
                        latest,
                    )
                    if operator_record is None:
                        record_error = "Không có Operator setup hoặc transaction mới nhất để lưu Record"
                    else:
                        logger.info(
                            "Đã lưu Record sale_number=%s operator_id=%s",
                            operator_record.get("sale_number"),
                            operator_record.get("operator_id"),
                        )
                except Exception as exc:
                    logger.exception("End hoàn thành nhưng không lưu được transaction/operator record")
                    record_error = f"{type(exc).__name__}: {exc}"
        if getattr(result, "state", None) == "UNKNOWN":
            device_runtime.mark_command_outcome_unknown(getattr(result, "message", "End command outcome UNKNOWN"))
        body = to_primitive(result)
        body["delivery_state"] = "ENDED" if body["state"] == "COMPLETED" else body["state"]
        if operator_record is not None:
            body["operator_record"] = operator_record
        if record_error is not None:
            body["record_error"] = record_error
        return body

    app.include_router(public_router)
    # Device reads are for warehouse staff; DISPATCHER accounts only book trips.
    app.include_router(router, dependencies=[Depends(require_roles("ADMIN", "OPERATOR"))])
    return app


app = create_app()
