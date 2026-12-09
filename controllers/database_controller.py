from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from lcp.exceptions import LCPConnectionError, LCPTimeoutError
from services.exceptions import DeviceAccessTimeoutError, DeviceCommandRejectedError, InvalidDeviceResponseError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.serialization import to_primitive
from security.jwt import AuthUser, get_current_user, hash_password, require_roles
from database.connection import database_health_check
from entities import Device, Driver, MeasurementNote, MeasurementSession, MeasurementSnapshot, User, Vehicle
from repositories.measurement_repository import claim_capture, get_snapshot
from schemas.entities import DeviceCreate, DriverCreate, NoteCreate, SessionCreate, SessionPlanUpdate, UserCreate, VehicleCreate
from services.measurement_session_service import measurement_session_service
from services.master_data_service import master_data_service

router = APIRouter(prefix="/api/v1", dependencies=[Depends(get_current_user)])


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


def _patch(model, row_id: int, payload: dict, request: Request):
    db = _db(request)
    try:
        return master_data_service.patch(db, model, row_id, payload)
    finally:
        db.close()


def _register_master(name: str, model, schema, *, user=False):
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
    creating.__annotations__["payload"] = schema
    def getting(row_id: int, request: Request):
        return _get(model, row_id, request)
    def patching(row_id: int, payload: dict, request: Request):
        allowed = {c.name for c in model.__table__.columns} - {"id", "created_at", "updated_at", "password_hash"}
        return _patch(model, row_id, {k: v for k, v in payload.items() if k in allowed}, request)
    def activating(row_id: int, payload: dict, request: Request):
        if "is_active" not in payload:
            raise HTTPException(422, "is_active is required")
        return _patch(model, row_id, {"is_active": bool(payload["is_active"])}, request)
    listing.__name__ = f"list_{name}"; creating.__name__ = f"create_{name}"; getting.__name__ = f"get_{name}"; patching.__name__ = f"patch_{name}"; activating.__name__ = f"status_{name}"
    router.add_api_route(base, listing, methods=["GET"], tags=[tag], dependencies=read_permissions)
    router.add_api_route(base, creating, methods=["POST"], status_code=201, tags=[tag],
                         dependencies=[Depends(require_roles("ADMIN"))])
    router.add_api_route(base + "/{row_id}", getting, methods=["GET"], tags=[tag], dependencies=read_permissions)
    router.add_api_route(base + "/{row_id}", patching, methods=["PATCH"], tags=[tag],
                         dependencies=[Depends(require_roles("ADMIN"))])
    router.add_api_route(base + "/{row_id}/status", activating, methods=["PATCH"], tags=[tag],
                         dependencies=[Depends(require_roles("ADMIN"))])


_register_master("users", User, UserCreate, user=True)
_register_master("drivers", Driver, DriverCreate)
_register_master("vehicles", Vehicle, VehicleCreate)
_register_master("devices", Device, DeviceCreate)


@router.get("/measurements/sessions", tags=["Measurement Operations"])
def list_sessions(request: Request, skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500), status: str | None = None, principal: AuthUser = Depends(get_current_user)):
    filters = {"status": status}
    if principal.role != "ADMIN":
        filters["operator_id"] = principal.id
    return _list(MeasurementSession, request, skip, limit, filters)


@router.post("/measurements/sessions", status_code=201, tags=["Measurement Operations"])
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
    if principal.role != "ADMIN" and session.operator_id != principal.id:
        raise HTTPException(403, "Operator chỉ được truy cập session của mình")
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
        if session.status != "IN_PROGRESS" or session.capture_status != "NOT_CAPTURED":
            raise HTTPException(409, "Chỉ có thể cập nhật kế hoạch khi session đang thực hiện và chưa capture")
        for field, value in fields.items():
            setattr(session, field, value)
        _commit(db)
        db.refresh(session)
        return _json(session)
    finally:
        db.close()


@router.post("/measurements/sessions/{session_id}/capture", tags=["Measurement Operations"])
def capture(session_id: int, request: Request, principal: AuthUser = Depends(get_current_user)):
    db = _db(request)
    try:
        session = _session_access(db, session_id, principal)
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


@router.post("/measurements/sessions/{session_id}/complete", tags=["Measurement Operations"])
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
        if session.status != "IN_PROGRESS":
            raise HTTPException(409, "Only an in-progress session can be cancelled")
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
        rows = db.scalars(select(MeasurementNote).where(MeasurementNote.session_id == session_id).offset(skip).limit(limit)).all()
        return {"items": [_json(row) for row in rows], "skip": skip, "limit": limit}
    finally:
        db.close()
