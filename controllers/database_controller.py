from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from lcp.exceptions import LCPConnectionError, LCPTimeoutError
from services.exceptions import DeviceAccessTimeoutError, DeviceCommandRejectedError, InvalidDeviceResponseError
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.serialization import to_primitive
from security.jwt import AuthUser, get_current_user, hash_password, require_roles
from database.connection import database_health_check
from entities import (
    Device,
    Driver,
    DriverHistory,
    MeasurementNote,
    MeasurementSession,
    MeasurementSnapshot,
    Operator,
    OperatorOrder,
    User,
    Vehicle,
)
from repositories.measurement_repository import claim_capture, get_snapshot
from schemas.entities import (
    DeviceCreate, DeviceUpdate, DriverCreate, DriverUpdate, NoteCreate, RegistrationCreate, SessionCreate,
    SessionPlanUpdate, StatusUpdate, UserCreate, UserUpdate, VehicleCreate, VehicleUpdate,
    OperatorCreate, OperatorOrderCreate, OperatorOrderUpdate, OperatorUpdate,
)
from api.errors import error_response
from services.measurement_session_service import DEVICE_STEPS, measurement_session_service
from services.master_data_service import master_data_service

router = APIRouter(prefix="/api/v1", dependencies=[Depends(get_current_user)])

# Warehouse staff: everyone except DISPATCHER, who only books trips.
STAFF = [Depends(require_roles("ADMIN", "OPERATOR"))]


@router.get("/health/db", summary="Check database connectivity", tags=["System"])
def database_health(request: Request):
    try:
        database_health_check(request.app.state.db_engine)
        return {"success": True, "data": {"database": "connected"}}
    except Exception:
        return JSONResponse(status_code=503, content={
            "success": False,
            "error": {"code": "DATABASE_UNAVAILABLE", "message": "Database connection failed; inspect the API server log."},
        })


def _db(request: Request) -> Session:
    return request.app.state.db_session_factory()


def _json(model: Any) -> dict:
    return master_data_service.serialize(model)


def _commit(db: Session):
    master_data_service.commit(db)


def _list(model, request: Request, skip: int, limit: int, filters: dict | None = None):
    db = _db(request)
    try:
        return master_data_service.list(db, model, offset=skip, limit=limit, filters=filters)
    finally:
        db.close()


def _create(model, payload: dict, request: Request):
    db = _db(request)
    try:
        return master_data_service.create(db, model, payload)
    finally:
        db.close()


def _get(model, row_id: int, request: Request):
    db = _db(request)
    try:
        return master_data_service.get(db, model, row_id)
    finally:
        db.close()


def _guard_self_lockout(row_id: int, values: dict, principal: AuthUser) -> None:
    """The caller is always an active ADMIN, so refusing self-deactivation or
    self-demotion is enough to guarantee at least one active ADMIN remains."""
    if row_id != principal.id:
        return
    if values.get("is_active", True) is False or values.get("role", "ADMIN") != "ADMIN":
        raise HTTPException(409, "Không thể tự vô hiệu hóa hoặc hạ quyền tài khoản đang đăng nhập")


def _patch(model, row_id: int, payload: dict, request: Request, principal: AuthUser | None = None):
    if model is User and principal is not None:
        _guard_self_lockout(row_id, payload, principal)
    db = _db(request)
    try:
        return master_data_service.patch(db, model, row_id, payload)
    finally:
        db.close()


def _register_master(name: str, model, schema, update_schema, *, user=False):
    base = f"/{name}"
    tag = "User Administration" if user else f"{name.title()} Management"
    read_permissions = [Depends(require_roles("ADMIN"))] if user else []
    def listing(request: Request, skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500), is_active: bool | None = None):
        return _list(model, request, skip, limit, {"is_active": is_active})
    def creating(payload: schema, request: Request):
        data = payload.model_dump()
        if user:
            data["password_hash"] = hash_password(data.pop("password"))
        return _create(model, data, request)
    # Module uses postponed annotations; closure-local schemas must be bound
    # explicitly so FastAPI can resolve the request body type.
    creating.__annotations__["payload"] = schema
    def getting(row_id: int, request: Request):
        return _get(model, row_id, request)
    def patching(row_id: int, payload: update_schema, request: Request, principal: AuthUser = Depends(get_current_user)):
        values = payload.model_dump(exclude_unset=True)
        if not values:
            raise HTTPException(422, "Cần gửi ít nhất một trường để cập nhật")
        return _patch(model, row_id, values, request, principal)
    patching.__annotations__["payload"] = update_schema
    def activating(row_id: int, payload: StatusUpdate, request: Request, principal: AuthUser = Depends(get_current_user)):
        return _patch(model, row_id, {"is_active": payload.is_active}, request, principal)
    listing.__name__ = f"list_{name}"; creating.__name__ = f"create_{name}"; getting.__name__ = f"get_{name}"; patching.__name__ = f"patch_{name}"; activating.__name__ = f"status_{name}"
    router.add_api_route(base, listing, methods=["GET"], tags=[tag], dependencies=read_permissions)
    router.add_api_route(base, creating, methods=["POST"], status_code=201, tags=[tag],
                         dependencies=[Depends(require_roles("ADMIN"))])
    router.add_api_route(base + "/{row_id}", getting, methods=["GET"], tags=[tag], dependencies=read_permissions)
    router.add_api_route(base + "/{row_id}", patching, methods=["PATCH"], tags=[tag],
                         dependencies=[Depends(require_roles("ADMIN"))])
    router.add_api_route(base + "/{row_id}/status", activating, methods=["PATCH"], tags=[tag],
                         dependencies=[Depends(require_roles("ADMIN"))])


_register_master("users", User, UserCreate, UserUpdate, user=True)
_register_master("drivers", Driver, DriverCreate, DriverUpdate)
_register_master("vehicles", Vehicle, VehicleCreate, VehicleUpdate)
_register_master("devices", Device, DeviceCreate, DeviceUpdate)
_register_master("operators", Operator, OperatorCreate, OperatorUpdate)
_register_master("operator-orders", OperatorOrder, OperatorOrderCreate, OperatorOrderUpdate)


@router.get("/rfid/drivers/status", tags=["RFID"], summary="Tài xế đang trong kho")
def list_rfid_drivers_in_yard(request: Request, limit: int = Query(500, ge=1, le=1000)):
    db = _db(request)
    try:
        rows = db.scalars(
            select(DriverHistory)
            .where(DriverHistory.status == "IN")
            .order_by(DriverHistory.check_in_time.desc())
            .limit(limit)
        ).all()
        items = []
        for row in rows:
            driver = db.scalar(select(Driver).where(Driver.driver_code == row.driver_id))
            items.append({
                "history": _json(row),
                "driver": _json(driver) if driver is not None else None,
            })
        return {"items": items, "limit": limit}
    finally:
        db.close()


@router.get("/rfid/drivers/history", tags=["RFID"], summary="Lịch sử tài xế ra vào kho")
def list_rfid_driver_history(
    request: Request,
    skip: int = Query(0, ge=0),
    limit: int = Query(500, ge=1, le=1000),
):
    db = _db(request)
    try:
        # MySQL does not support the PostgreSQL "NULLS LAST" syntax.
        # For DESC, MySQL places NULL values after non-NULL values.
        statement = select(DriverHistory).order_by(
            DriverHistory.check_out_time.desc(),
            DriverHistory.check_in_time.desc(),
        )
        rows = db.scalars(statement.offset(skip).limit(limit)).all()
        items = []
        for row in rows:
            driver = db.scalar(select(Driver).where(Driver.driver_code == row.driver_id))
            items.append({
                "history": _json(row),
                "driver": _json(driver) if driver is not None else None,
            })
        return {"items": items, "skip": skip, "limit": limit}
    finally:
        db.close()


@router.get("/measurements/sessions", tags=["Measurement Operations"])
def list_sessions(request: Request, skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500), status: str | None = None, principal: AuthUser = Depends(get_current_user)):
    statement = select(MeasurementSession)
    visible = measurement_session_service.visible_sessions_filter(principal)
    if visible is not None:
        statement = statement.where(visible)
    if status is not None:
        statement = statement.where(MeasurementSession.status == status)
    db = _db(request)
    try:
        rows = db.scalars(statement.order_by(MeasurementSession.id.desc()).offset(skip).limit(limit)).all()
        return {"items": [_json(row) for row in rows], "skip": skip, "limit": limit}
    finally:
        db.close()


@router.post("/measurements/registrations", status_code=201, tags=["Trip Registration"],
             dependencies=[Depends(require_roles("ADMIN", "DISPATCHER"))])
def create_registration(payload: RegistrationCreate, request: Request, principal: AuthUser = Depends(get_current_user)):
    """Book a trip in advance; it waits as REGISTERED until a bay operator accepts it."""
    db = _db(request)
    try:
        session = measurement_session_service.create_registration(db, payload, principal)
        _commit(db)
        db.refresh(session)
        return _json(session)
    finally:
        db.close()


@router.post("/measurements/sessions/{session_id}/accept", tags=["Trip Registration"], dependencies=STAFF)
def accept_registration(session_id: int, request: Request, principal: AuthUser = Depends(get_current_user)):
    """Truck arrived: the bay operator takes the booking (REGISTERED -> IN_PROGRESS)."""
    db = _db(request)
    try:
        # No ownership check: any staff member may take a pending booking, and
        # whoever loses a race gets the same 409 regardless of timing.
        if db.get(MeasurementSession, session_id) is None:
            raise HTTPException(404, "Measurement session not found")
        if not measurement_session_service.accept(db, session_id, principal):
            raise HTTPException(409, "Đăng ký đã được nhận bởi người khác hoặc không còn ở trạng thái REGISTERED")
        session = db.get(MeasurementSession, session_id)
        db.refresh(session)
        return _json(session)
    finally:
        db.close()


def _device_step(step_name: str, session_id: int, request: Request, principal: AuthUser):
    step = DEVICE_STEPS[step_name]
    db = _db(request)
    try:
        session = _session_access(db, session_id, principal)
        measurement_session_service.check_device_step(session, step)
        current_step, target = session.delivery_step, session.target_quantity
    finally:
        # Never hold a DB session open across device I/O.
        db.close()
    runtime = request.app.state.device_runtime
    try:
        result = measurement_session_service.run_device_step(runtime, step, target)
    except ValueError as exc:
        return error_response("INVALID_PRESET_VALUE", str(exc), 422)
    device = None
    db = _db(request)
    try:
        if result.get("state") == step.success_state:
            measurement_session_service.advance_step(db, session_id, step, current_step)
    finally:
        db.close()
    if step.name in ("start", "end") and result.get("state") != step.success_state:
        # Real devices can take longer than the verification window: read the
        # actual delivery state (read-only) so the step reflects the device and
        # the operator is not invited to send the same command again.
        try:
            _, device, _ = _sync_with_device(session_id, request)
        except Exception:  # noqa: BLE001 - the command result is still reported
            device = None
    db = _db(request)
    try:
        session = db.get(MeasurementSession, session_id)
        return {"success": bool(result.get("success")), "session": _json(session), "result": result, "device": device}
    finally:
        db.close()


def _sync_with_device(session_id: int, request: Request):
    """Align ``delivery_step`` with the device's real delivery state (read-only)."""
    db = _db(request)
    try:
        current_step = db.get(MeasurementSession, session_id).delivery_step
    finally:
        db.close()
    status = measurement_session_service.read_delivery_status(request.app.state.device_runtime)
    new_step = measurement_session_service.synced_step(current_step, status)
    changed = False
    if new_step:
        db = _db(request)
        try:
            changed = measurement_session_service.set_step(db, session_id, current_step, new_step)
        finally:
            db.close()
    return new_step if changed else current_step, measurement_session_service.describe_status(status), changed


@router.post("/measurements/sessions/{session_id}/load-preset", tags=["Trip Registration"], dependencies=STAFF)
def load_preset(session_id: int, request: Request, principal: AuthUser = Depends(get_current_user)):
    """Write the booked quantity as the Gross preset (Field 5)."""
    return _device_step("load-preset", session_id, request, principal)


@router.post("/measurements/sessions/{session_id}/start", tags=["Trip Registration"], dependencies=STAFF)
def start_session_delivery(session_id: int, request: Request, principal: AuthUser = Depends(get_current_user)):
    """Start the delivery without overwriting the loaded preset."""
    return _device_step("start", session_id, request, principal)


@router.post("/measurements/sessions/{session_id}/end", tags=["Trip Registration"], dependencies=STAFF)
def end_session_delivery(session_id: int, request: Request, principal: AuthUser = Depends(get_current_user)):
    """End the delivery. Also works when Start was not confirmed in time.

    If the session still says PRESET_LOADED, the device is read first: when it
    reports an active delivery the session moves to STARTED and End is sent;
    otherwise nothing is sent and 409 explains that no delivery is open.
    """
    db = _db(request)
    try:
        session = _session_access(db, session_id, principal)
        open_session = session.status == "IN_PROGRESS" and session.capture_status == "NOT_CAPTURED"
        stuck_before_start = open_session and session.delivery_step == "PRESET_LOADED"
    finally:
        db.close()
    if stuck_before_start:
        step, device, _ = _sync_with_device(session_id, request)
        if step != "STARTED":
            raise HTTPException(409, f"Không gửi End: {device['label']}")
    return _device_step("end", session_id, request, principal)


@router.post("/measurements/sessions/{session_id}/sync", tags=["Trip Registration"], dependencies=STAFF)
def sync_session_with_device(session_id: int, request: Request, principal: AuthUser = Depends(get_current_user)):
    """Read the device (read-only) and move the step to match it; sends no command."""
    db = _db(request)
    try:
        session = _session_access(db, session_id, principal)
        if session.status != "IN_PROGRESS" or session.capture_status != "NOT_CAPTURED":
            raise HTTPException(409, "Chỉ đồng bộ khi phiên đang thực hiện và chưa chốt số")
    finally:
        db.close()
    _, device, changed = _sync_with_device(session_id, request)
    db = _db(request)
    try:
        return {"success": True, "changed": changed, "device": device,
                "session": _json(db.get(MeasurementSession, session_id))}
    finally:
        db.close()


@router.post("/measurements/sessions", status_code=201, tags=["Measurement Operations"], dependencies=STAFF)
def create_session(payload: SessionCreate, request: Request, principal: AuthUser = Depends(get_current_user)):
    if payload.operator_id is not None and payload.operator_id != principal.id and principal.role != "ADMIN":
        raise HTTPException(403, "Operator chỉ có thể tạo session đứng tên chính mình")
    data = payload.model_dump()
    data["operator_id"] = payload.operator_id or principal.id
    db = _db(request)
    try:
        if db.scalar(select(MeasurementSession.id).where(MeasurementSession.session_code == payload.session_code)):
            raise HTTPException(409, "session_code đã được sử dụng; hãy chọn mã session khác")
        references = (
            ("operator_id", User), ("driver_id", Driver),
            ("vehicle_id", Vehicle), ("device_id", Device),
        )
        for field, model in references:
            referenced = db.get(model, data[field])
            if referenced is None:
                raise HTTPException(422, f"{field}={data[field]} không tồn tại")
            if not referenced.is_active:
                raise HTTPException(409, f"{field}={data[field]} đang bị vô hiệu hóa")
    finally:
        db.close()
    return _create(MeasurementSession, data, request)


def _session_access(db: Session, session_id: int, principal: AuthUser) -> MeasurementSession:
    session = db.get(MeasurementSession, session_id)
    if session is None:
        raise HTTPException(404, "Measurement session not found")
    if not measurement_session_service.can_access(session, principal):
        raise HTTPException(403, "Không có quyền truy cập phiên đo này")
    return session


@router.get("/measurements/sessions/{session_id}", tags=["Measurement Operations"])
def read_session(session_id: int, request: Request, principal: AuthUser = Depends(get_current_user)):
    db = _db(request)
    try:
        return _json(_session_access(db, session_id, principal))
    finally:
        db.close()


@router.patch("/measurements/sessions/{session_id}", tags=["Measurement Operations"])
def update_session_plan(session_id: int, payload: SessionPlanUpdate, request: Request, principal: AuthUser = Depends(get_current_user)):
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(422, "Cần gửi ít nhất một trường kế hoạch phiên đo")
    db = _db(request)
    try:
        session = _session_access(db, session_id, principal)
        editable = (
            session.status == "REGISTERED"
            or (principal.role != "DISPATCHER" and session.status == "IN_PROGRESS")
        )
        if not editable or session.capture_status != "NOT_CAPTURED" or session.delivery_step != "NONE":
            raise HTTPException(409, "Chỉ sửa kế hoạch khi phiên chưa nạp preset và chưa chốt số")
        for field, value in fields.items():
            setattr(session, field, value)
        _commit(db)
        db.refresh(session)
        return _json(session)
    finally:
        db.close()


@router.post("/measurements/sessions/{session_id}/capture", tags=["Measurement Operations"], dependencies=STAFF)
def capture(session_id: int, request: Request, principal: AuthUser = Depends(get_current_user)):
    db = _db(request)
    try:
        session = _session_access(db, session_id, principal)
        if session.registered_by is not None and session.delivery_step != "ENDED":
            # Registration flow: capture the final figures only after End.
            raise HTTPException(409, "Cần kết thúc (End) lần xuất trước khi chốt số")
        if not claim_capture(db, session_id):
            raise HTTPException(409, "Capture is already in progress, finished, or the session is not in progress")
        session = db.get(MeasurementSession, session_id)
        device = db.get(Device, session.device_id)
        if device is None or not device.is_active:
            session.capture_status = "FAILED"
            db.commit()
            raise HTTPException(409, "The session device is unavailable or inactive")
    finally:
        db.close()

    try:
        payload = measurement_session_service.read_snapshot_payload(request.app.state.device_runtime)
        payload["captured_at"] = datetime.now(timezone.utc)
        db = _db(request)
        try:
            current = db.get(MeasurementSession, session_id)
            db.add(MeasurementSnapshot(session_id=session_id, **payload))
            current.capture_status = "CAPTURED"
            _commit(db)
            snap = get_snapshot(db, session_id)
            db.refresh(snap)
            return _json(snap)
        finally:
            db.close()
    except Exception as exc:
        failed_db = _db(request)
        try:
            current = failed_db.get(MeasurementSession, session_id)
            if current and current.capture_status == "CAPTURING":
                current.capture_status = "FAILED"
                failed_db.commit()
        finally:
            failed_db.close()
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, (LCPConnectionError, LCPTimeoutError, DeviceAccessTimeoutError, DeviceCommandRejectedError, InvalidDeviceResponseError)):
            raise
        raise HTTPException(502, f"Device measurement capture failed: {exc}") from exc


@router.get("/measurements/sessions/{session_id}/snapshot", tags=["Measurement Operations"])
def read_snapshot(session_id: int, request: Request, principal: AuthUser = Depends(get_current_user)):
    db = _db(request)
    try:
        _session_access(db, session_id, principal)
        snapshot = get_snapshot(db, session_id)
        if snapshot is None:
            raise HTTPException(404, "Measurement snapshot not found")
        return _json(snapshot)
    finally:
        db.close()


@router.post("/measurements/sessions/{session_id}/complete", tags=["Measurement Operations"], dependencies=STAFF)
def complete_session(session_id: int, request: Request, principal: AuthUser = Depends(get_current_user)):
    db = _db(request)
    try:
        session = _session_access(db, session_id, principal)
        if session.status != "IN_PROGRESS" or session.capture_status != "CAPTURED" or get_snapshot(db, session_id) is None:
            raise HTTPException(409, "Session can complete only after one successful capture")
        session.status = "COMPLETED"
        session.completed_at = datetime.now(timezone.utc)
        _commit(db)
        db.refresh(session)
        return _json(session)
    finally:
        db.close()


@router.post("/measurements/sessions/{session_id}/cancel", tags=["Measurement Operations"])
def cancel_session(session_id: int, request: Request, principal: AuthUser = Depends(get_current_user)):
    db = _db(request)
    try:
        session = _session_access(db, session_id, principal)
        if session.status not in ("REGISTERED", "IN_PROGRESS"):
            raise HTTPException(409, "Chỉ hủy được phiên đã đăng ký hoặc đang thực hiện")
        if principal.role == "DISPATCHER" and session.status != "REGISTERED":
            raise HTTPException(409, "Xe đã được nhận tại giàn; liên hệ kho để hủy")
        session.status = "CANCELLED"
        _commit(db)
        db.refresh(session)
        return _json(session)
    finally:
        db.close()


@router.post("/measurements/sessions/{session_id}/notes", status_code=201, tags=["Measurement Operations"])
def create_note(session_id: int, payload: NoteCreate, request: Request, principal: AuthUser = Depends(get_current_user)):
    if payload.operator_id is not None and payload.operator_id != principal.id:
        raise HTTPException(403, "Operator chỉ có thể ghi note bằng tài khoản của mình")
    db = _db(request)
    try:
        _session_access(db, session_id, principal)
    finally:
        db.close()
    return _create(MeasurementNote, {"operator_id": principal.id, "content": payload.content, "session_id": session_id}, request)


@router.get("/measurements/sessions/{session_id}/notes", tags=["Measurement Operations"])
def list_notes(session_id: int, request: Request, skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500), principal: AuthUser = Depends(get_current_user)):
    db = _db(request)
    try:
        _session_access(db, session_id, principal)
        rows = db.scalars(
            select(MeasurementNote).where(MeasurementNote.session_id == session_id)
            .order_by(MeasurementNote.id).offset(skip).limit(limit)
        ).all()
        return {"items": [_json(row) for row in rows], "skip": skip, "limit": limit}
    finally:
        db.close()
