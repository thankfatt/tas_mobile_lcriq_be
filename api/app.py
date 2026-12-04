"""FastAPI application cho LCR.iQ Integration System."""

from __future__ import annotations

import logging
from html import escape
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Callable, Literal

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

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
from services.security_service import SecurityService
from services.status_service import DeviceStatusService
from services.measurement_service import MeasurementService
from services.delivery_details_service import DeliveryDetailsService

from .config import ApiSettings
from .idempotency import CommandIdempotencyStore, IdempotencyConflictError
from .log_store import LogStore
from .runtime import DeviceRuntime
from .schemas import (
    AcknowledgeTransactionRequest, DeliveryCommandRequest,
    DeviceSnapshotResponse, PresetRequest, StartDeliveryRequest,
)
from .serialization import to_primitive
from .readable import (
    decode_field_type,
    decode_field_value,
    decode_return_code,
    field_identity,
    readable_data,
    readable_field,
)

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


def _error(code: str, message: str, status_code: int, details: Any = None) -> JSONResponse:
    payload: dict[str, Any] = {"success": False, "error": {"code": code, "message": message}}
    if details is not None:
        payload["error"]["details"] = details
    # Additive metadata: handlers return only after request-scoped session
    # cleanup (or before opening one), so no device socket remains held.
    payload["meta"] = {"data_quality": "ERROR", "session_closed": True}
    return JSONResponse(status_code=status_code, content=payload)


def create_app(
    runtime: DeviceRuntime | None = None,
    settings: ApiSettings | None = None,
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

    app = FastAPI(
        title="LCR.iQ Integration API",
        version="1.0.0",
        description="REST API kết nối ReactJS với thiết bị LCR.iQ qua TCP/LCP.",
        lifespan=lifespan,
    )
    app.state.device_runtime = device_runtime
    app.state.settings = app_settings
    log_store = LogStore(app_settings.log_database_path)
    command_store = CommandIdempotencyStore(app_settings.log_database_path)
    app.state.log_store = log_store

    @app.middleware("http")
    async def persist_request_logs(request: Request, call_next):
        response = None
        try:
            response = await call_next(request)
            return response
        finally:
            path = request.url.path
            if not path.startswith("/api/v1/logs") and path not in {"/", "/health"}:
                status_code = response.status_code if response is not None else 500
                device_id = getattr(device_runtime, "device_id", None)
                is_device_request = path.startswith("/api/")
                log_store.record_system_log(
                    device_id=device_id,
                    level="ERROR" if status_code >= 400 else "INFO",
                    source="http_api",
                    message=f"{request.method} {path} -> HTTP {status_code}",
                )
                if is_device_request and device_id:
                    log_store.record_device_log(
                        device_id=device_id,
                        action=f"{request.method} {path}",
                        result="ERROR" if status_code >= 400 else "SUCCESS",
                        details=f"HTTP {status_code}",
                    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(app_settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_: Request, exc: RequestValidationError):
        return _error("VALIDATION_ERROR", "Dữ liệu request không hợp lệ", 422, jsonable_encoder(exc.errors()))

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

    router = APIRouter()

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

    def run_idempotent_command(
        command_id: str,
        operation: str,
        request_payload: dict[str, Any],
        execute: Callable[[], dict[str, Any]],
    ) -> dict[str, Any] | JSONResponse:
        device_id = device_runtime.device_id
        if not device_id:
            return _error(
                "DEVICE_ID_UNAVAILABLE",
                "Chưa đọc được Serial ID của thiết bị; hãy đồng bộ dashboard trước khi gửi lệnh",
                503,
            )
        try:
            claim = command_store.claim(
                command_id,
                device_id,
                operation,
                request_payload,
            )
        except IdempotencyConflictError as exc:
            return _error("IDEMPOTENCY_CONFLICT", str(exc), 409)

        if not claim.claimed:
            if claim.status in {"COMPLETED", "UNKNOWN"} and claim.response is not None:
                replay = dict(claim.response)
                replay["idempotent_replay"] = True
                return replay
            return JSONResponse(
                status_code=409,
                content={
                    "success": False,
                    "state": "UNKNOWN",
                    "command_id": command_id,
                    "error": {
                        "code": "COMMAND_OUTCOME_UNKNOWN",
                        "message": (
                            "Lệnh cùng ID đang xử lý hoặc chưa rõ kết quả; "
                            "không gửi lại. Đọc dashboard để đồng bộ trạng thái."
                        ),
                    },
                    "meta": {"data_quality": "UNKNOWN"},
                },
            )

        persisted = False
        try:
            response = execute()
            response["command_id"] = command_id
            response["idempotent_replay"] = False
            state = str(response.get("state", "")).upper()
            is_unknown = state in {"UNKNOWN", "QUEUED"}
            command_store.complete(
                command_id,
                status="UNKNOWN" if is_unknown else "COMPLETED",
                response=response,
            )
            persisted = True
            if is_unknown:
                device_runtime.mark_command_outcome_unknown(
                    str(response.get("message", "Kết quả lệnh chưa xác định"))
                )
            return response
        finally:
            if not persisted:
                device_runtime.mark_command_outcome_unknown(
                    f"Kết quả lệnh {operation} chưa được xác nhận"
                )
                command_store.complete(
                    command_id,
                    status="UNKNOWN",
                    response={
                        "success": False,
                        "state": "UNKNOWN",
                        "message": (
                            "Backend bị gián đoạn khi xử lý lệnh; "
                            "đọc lại trạng thái thiết bị, không tự gửi lại."
                        ),
                        "command_id": command_id,
                    },
                )

    def read_named_field(field_number: int) -> dict[str, Any]:
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            return read_field_result(services, field_number, start)

    @router.get("/health")
    def health() -> dict[str, Any]:
        return {"success": True, "api": "UP", "device": device_runtime.get_status()["connection_state"]}

    @router.get("/api/v1/logs/system")
    def get_system_logs(
        device_id: str = Query(min_length=1, max_length=128),
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        return {
            "success": True,
            "data": log_store.read_system_logs(device_id, limit=limit, offset=offset),
            "meta": {"device_id": device_id, "limit": limit, "offset": offset},
        }

    @router.get("/api/v1/logs/device")
    def get_device_logs(
        device_id: str = Query(min_length=1, max_length=128),
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        return {
            "success": True,
            "data": log_store.read_device_logs(device_id, limit=limit, offset=offset),
            "meta": {"device_id": device_id, "limit": limit, "offset": offset},
        }

    @router.get("/", response_class=HTMLResponse, include_in_schema=False)
    def security_dashboard() -> HTMLResponse:
        target = escape(f"{app_settings.device_host}:{app_settings.device_port}")
        page = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>LCR.iQ Security</title><style>
body{font:16px system-ui,sans-serif;max-width:760px;margin:40px auto;padding:0 18px;color:#17212b;background:#f4f7fa}main{background:#fff;border:1px solid #d8e0e8;border-radius:12px;padding:24px}h1{margin-top:0}button{padding:10px 18px;border:0;border-radius:7px;background:#1266a8;color:white;font-size:1rem;cursor:pointer}button:disabled{opacity:.55;cursor:wait}.meta{color:#475569;margin:8px 0 20px}.status{font-weight:600}dl{display:grid;grid-template-columns:1fr 1fr;gap:12px}.field{border-top:1px solid #e5eaf0;padding:14px 0}dt{font-weight:600}dd{margin:4px 0 0}.error{color:#b42318}.ok{color:#087443}
</style></head><body><main><h1>LCR.iQ Security</h1><p>API: <span id="api" class="status">Checking</span></p><p>Device: <span id="device" class="status">Not read</span> — <code>__DEVICE__</code></p><button id="refresh">Refresh from device</button><p id="message" class="meta">Manual refresh only. Each read opens and closes one device session.</p>
<dl><div class="field"><dt>Field 19 — Date Format</dt><dd id="f19">Not read</dd></div><div class="field"><dt>Field 73 — User Security</dt><dd id="f73">Not read</dd></div><div class="field"><dt>Field 275 — Menu Access Protection</dt><dd id="f275">Not read</dd></div></dl></main><script>
const button=document.getElementById('refresh');async function refresh(){button.disabled=true;document.getElementById('device').textContent='Reading…';document.getElementById('message').textContent='';for(const id of [19,73,275]){const el=document.getElementById('f'+id);el.textContent='Reading…';el.className=''}try{const h=await fetch('/health');const health=await h.json();document.getElementById('api').textContent=health.api==='UP'?'UP':'ERROR';const r=await fetch('/api/v1/device/security',{cache:'no-store'});const body=await r.json();document.getElementById('device').textContent=body.success?'Read successful; session closed':'Read incomplete; session closed';for(const [key,id] of [['date_format',19],['user_security',73],['menu_access_protection',275]]){const f=body.data?.[key],el=document.getElementById('f'+id);el.textContent=f?(f.status==='OK'?`${f.displayValue} (raw ${f.value})`:`ERROR: ${f.error||'field read failed'}`):'No field data';el.className=f?.status==='OK'?'ok':'error'}document.getElementById('message').textContent=body.meta?.timestamp?`Updated ${body.meta.timestamp} · ${body.meta.data_quality}`:(body.error?.message||'Response received')}catch(e){document.getElementById('device').textContent='Connection/API error';document.getElementById('message').textContent=String(e);document.getElementById('message').className='meta error'}finally{button.disabled=false}}button.addEventListener('click',refresh);fetch('/health').then(r=>r.json()).then(x=>document.getElementById('api').textContent=x.api||'ERROR').catch(()=>document.getElementById('api').textContent='DOWN');
</script></body></html>'''.replace("__DEVICE__", target)
        return HTMLResponse(page)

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

    @router.get("/api/v1/device/snapshot", response_model=DeviceSnapshotResponse)
    def get_dashboard_snapshot() -> dict[str, Any]:
        """Read dashboard identity/status/measurements in exactly one session."""
        with device_runtime.device_session() as services:
            snapshot = device_runtime.collect_dashboard_snapshot(services)
            device_runtime._publish_snapshot(snapshot)
        measurements = to_primitive(snapshot["measurements"])
        if isinstance(measurements, dict):
            # Delivery status is represented once at the top level of data.
            measurements.pop("delivery_status", None)
            measurement_labels = readable_data(measurements)
            for key, value in measurement_labels.items():
                if key in measurements:
                    measurements[key] = value
        identity = to_primitive(snapshot["identity"])
        if isinstance(identity, dict):
            identity["label_vi"] = "Thông tin nhận diện do thiết bị trả về"
        firmware = to_primitive(snapshot["firmware"])
        if isinstance(firmware, dict):
            firmware["display"] = f"{firmware['major']}.{firmware['minor']}"
            firmware["label_vi"] = "Phiên bản firmware"
        machine_status = to_primitive(snapshot["machine_status"])
        if isinstance(machine_status, dict):
            machine_status = {"raw": machine_status, "decoded": readable_data(machine_status)}
        delivery_status = to_primitive(snapshot["delivery_status"])
        if isinstance(delivery_status, dict):
            delivery_status = {
                "raw": delivery_status,
                "decoded": readable_data(delivery_status),
            }
        return {
            "success": True,
            "data": {
                "identity": identity,
                "firmware": firmware,
                "machine_status": machine_status,
                "measurements": measurements,
                "delivery_status": delivery_status,
            },
            "meta": {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data_quality": "PARTIAL" if snapshot["warnings"] else "GOOD",
                "warnings": snapshot["warnings"],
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

    @router.get("/api/device/security-level")
    def get_security_level() -> dict[str, Any]:
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            return read_result(services, services.device.get_security_level(), start)

    @router.get("/api/v1/device/security", summary="Read documented Security settings")
    def get_security_settings() -> dict[str, Any]:
        with device_runtime.device_session() as services:
            data = SecurityService(services.device).read_security()
        has_errors = any(field["status"] != "OK" for field in data.values())
        return {
            "success": not has_errors,
            "data": data,
            "meta": {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "session_closed": True,
                "data_quality": "PARTIAL" if has_errors else "GOOD",
            },
        }

    @router.get("/api/device/status")
    def get_machine_status() -> dict[str, Any]:
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            return read_result(services, services.device.get_machine_status(), start)

    @router.get("/api/v1/device/status", summary="Read documented machine and delivery status")
    def get_device_status_v1() -> dict[str, Any]:
        with device_runtime.device_session() as services:
            data = DeviceStatusService(services.device).read_status()
        has_unknown = (
            data["machine_state"]["status"] == "UNKNOWN"
            or data["wm_mode_active"]["status"] == "UNKNOWN"
        )
        has_errors = any(data["error_flags"][key] for key in (
            "program_checksum_error", "temperature_hardware_error", "watchdog_reset",
            "compensation_setup_error", "temperature_out_of_range", "meter_calibration_error",
            "pulser_reversals_error", "preset_field_error", "power_failure_over_15_seconds",
            "printer_offline_or_busy", "critical_data_access_error",
        ))
        return {
            "success": True,
            "data": data,
            "meta": {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "session_closed": True,
                "data_quality": "PARTIAL" if has_unknown else ("WARNING" if has_errors else "GOOD"),
            },
        }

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

    @router.get("/api/v1/device/dashboard", summary="Read mobile dashboard in one device session")
    def get_device_dashboard() -> dict[str, Any]:
        """Collect the mobile dashboard fields without opening separate device sessions."""
        with device_runtime.device_session() as services:
            measurements = MeasurementService(services.device).read_measurements()
            delivery_details = DeliveryDetailsService(services.device).read()
            status = DeviceStatusService(services.device).read_status()
            last_delivery = services.transactions.get_last_delivery_summary()
            device_id = None
            try:
                serial_field = services.device.get_field(80)
                device_id = serial_field.raw.split(b"\x00", 1)[0].decode("ascii").strip()
                if not device_id:
                    device_id = None
            except (DeviceCommandRejectedError, InvalidDeviceResponseError, UnicodeDecodeError) as exc:
                warnings_for_device_id = [{
                    "code": "DEVICE_ID_UNAVAILABLE",
                    "message": f"Không đọc được Serial ID từ Field 80: {exc}",
                }]
            else:
                warnings_for_device_id = []
            device_runtime.set_device_id(device_id)

        quality_values = (
            measurements["data_quality"],
            delivery_details["data_quality"],
            last_delivery["data_quality"],
            "PARTIAL" if status["wm_mode_active"]["status"] != "OK" or warnings_for_device_id else "GOOD",
        )
        data_quality = "PARTIAL" if any(value != "GOOD" for value in quality_values) else "GOOD"
        warnings = [
            *measurements["warnings"],
            *delivery_details["warnings"],
            *last_delivery["warnings"],
            *warnings_for_device_id,
        ]
        return {
            "success": True,
            "data": {
                "device_id": device_id,
                "measurements": to_primitive(measurements["fields"]),
                "delivery_details": to_primitive(delivery_details["fields"]),
                "device_status": to_primitive(status),
                "last_delivery": to_primitive({
                    key: value
                    for key, value in last_delivery.items()
                    if key not in {"warnings", "data_quality"}
                }),
            },
            "meta": {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data_quality": data_quality,
                "warnings": to_primitive(warnings),
                "session_closed": True,
            },
        }

    @router.get("/api/delivery/status")
    def get_delivery_status() -> dict[str, Any]:
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            return read_result(services, services.device.get_delivery_status(), start)

    @router.post("/api/delivery/preset")
    def set_delivery_preset(payload: PresetRequest) -> dict[str, Any]:
        with device_runtime.device_session() as services:
            result = services.delivery.set_preset(payload.value, payload.field_number)
        if getattr(result, "state", None) == "UNKNOWN":
            device_runtime.mark_command_outcome_unknown(getattr(result, "message", "Preset command outcome UNKNOWN"))
        body = to_primitive(result)
        body["delivery_state"] = body["state"]
        return body

    @router.post("/api/delivery/start")
    @router.post("/api/start", include_in_schema=False)
    def start_delivery(payload: StartDeliveryRequest) -> Any:
        def execute() -> dict[str, Any]:
            with device_runtime.device_session() as services:
                result = services.delivery.start_delivery(
                    payload.effective_preset,
                    payload.preset_field,
                )
            body = to_primitive(result)
            body["delivery_state"] = body["state"]
            return body

        return run_idempotent_command(
            str(payload.command_id),
            "START",
            {
                "preset_value": payload.effective_preset,
                "preset_field": payload.preset_field,
            },
            execute,
        )

    @router.post("/api/delivery/stop")
    @router.post("/api/stop", include_in_schema=False)
    @router.post("/api/delivery/pause")
    @router.post("/api/pause", include_in_schema=False)
    def stop_delivery(payload: DeliveryCommandRequest) -> Any:
        def execute() -> dict[str, Any]:
            with device_runtime.device_session() as services:
                result = services.delivery.stop_delivery()
            body = to_primitive(result)
            body["delivery_state"] = body["state"]
            return body

        return run_idempotent_command(
            str(payload.command_id),
            "PAUSE",
            {},
            execute,
        )

    @router.post("/api/delivery/end")
    @router.post("/api/end", include_in_schema=False)
    def end_delivery(payload: DeliveryCommandRequest) -> Any:
        def execute() -> dict[str, Any]:
            with device_runtime.device_session() as services:
                result = services.delivery.end_delivery()
            body = to_primitive(result)
            body["delivery_state"] = (
                "ENDED" if body["state"] == "COMPLETED" else body["state"]
            )
            return body

        return run_idempotent_command(
            str(payload.command_id),
            "END",
            {},
            execute,
        )

    @router.get("/api/transactions")
    def get_transactions(delete: bool = Query(default=False)) -> dict[str, Any]:
        """Đọc transaction cũ nhất; GET không bao giờ xóa dữ liệu."""
        if delete:
            return _error(
                "DESTRUCTIVE_GET_NOT_ALLOWED",
                "Không thể xóa transaction bằng GET. Dùng POST /api/transactions/acknowledge với confirm=true.",
                405,
            )
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            # Chỉ đọc, gom trong cùng session LCP; context manager luôn đóng
            # TCP khi trả kết quả hoặc khi một phép đọc phát sinh lỗi.
            with services.coordinator.operation("api_get_transactions"):
                delivery_status = services.device.get_delivery_status()
                transaction = services.transactions.get_oldest_transaction()
                last_details = services.transactions.get_last_delivery_details()
            items = [to_primitive(transaction)] if transaction is not None else []
            last = to_primitive(last_details)
            last_delivery = {
                "product_id": last.get("product_number"),
                "sale_number": last.get("sale_number"),
                "start_time": last.get("start_time"),
                "finish_time": last.get("finish_time"),
                "gross_qty": last.get("gross_quantity"),
                "net_qty": last.get("net_quantity"),
            }

            return {
                "success": True,
                "has_new_saved": delivery_status.transaction_saved,
                "count": len(items),
                "transactions": items,
                "oldest_transaction": items[0] if items else None,
                "last_delivery": last_delivery,
                "readable": {"has_new_saved": {"value": delivery_status.transaction_saved,
                                                       "label_vi": "Có transaction mới đã lưu" if delivery_status.transaction_saved else "Không có transaction mới đã lưu"},
                             "delivery_status": readable_data(to_primitive(delivery_status)).get("delivery_status")},
                "diagnostics": services.client.get_exchanges(start),
                "message": "Đã đọc transaction cũ nhất" if items else "Không còn transaction trong thiết bị",
                "session_closed": True,
            }

    @router.get("/api/v1/transactions/oldest")
    def get_oldest_transaction_v1() -> Any:
        if not app_settings.enable_transaction_record_read:
            return _error("TRANSACTION_READ_DISABLED", "Transaction Record read đang tắt; cần xác minh hành vi buffer thiết bị trước khi bật.", 503)
        with device_runtime.device_session() as services:
            rc, record = services.transactions.read_oldest_transaction_response()
        return {"success": True, "data": to_primitive(record), "meta": {
            "return_code": rc,
            "return_code_status": "OK" if rc == 0 else "UNKNOWN / UNVERIFIED_DEVICE_RESPONSE_CODE",
            "data_quality": "GOOD" if record is not None else "UNKNOWN",
            "session_closed": True,
        }}

    @router.post("/api/transactions/acknowledge")
    def acknowledge_transaction(payload: AcknowledgeTransactionRequest) -> dict[str, Any]:
        if not payload.confirm:
            return _error(
                "CONFIRMATION_REQUIRED",
                "Thao tác xóa transaction cần confirm=true và expected_sale_number chính xác.",
                400,
            )
        with device_runtime.device_session() as services:
            result = services.transactions.acknowledge_oldest_transaction(payload.expected_sale_number)
        if result.state == "UNKNOWN":
            device_runtime.mark_command_outcome_unknown(result.message)
        return to_primitive(result)

    @router.get("/api/transactions/last-delivery")
    def get_last_delivery() -> dict[str, Any]:
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            return read_result(services, services.transactions.get_last_delivery_details(), start)

    @router.get("/api/ticket")
    def get_ticket(max_lines: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
        with device_runtime.device_session() as services:
            start = services.client.exchange_sequence
            ticket = services.transactions.read_ticket(max_lines=max_lines)
            return {
                "success": True,
                "line_count": len(ticket.lines),
                "ticket_text": ticket.text,
                "lines": list(ticket.lines),
                "truncated": ticket.truncated,
                "diagnostics": services.client.get_exchanges(start),
                "session_closed": True,
            }

    app.include_router(router)
    return app


app = create_app()
