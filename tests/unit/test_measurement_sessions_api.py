from contextlib import contextmanager
from struct import pack
from threading import Lock

import pytest
from types import SimpleNamespace
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from api.app import create_app
from api.auth import AuthUser, create_access_token, get_current_user, hash_password, require_roles, verify_password, _decode_token
from api.config import ApiSettings
from database.base import Base
from models import Device, Driver, MeasurementSession, MeasurementSnapshot, User, Vehicle
from routers.auth_api import LoginRequest, login
from routers.database_api import capture, complete_session, create_session, database_health, read_session
from schemas.entities import SessionCreate
from services.models import FieldValue


class CaptureDevice:
    def __init__(self, fail=False):
        self.fail = fail
        self.reads = 0

    def get_field(self, number):
        self.reads += 1
        if self.fail:
            raise RuntimeError("simulated device read failure")
        raw = {
            39: b"\x00", 38: b"\x01", 41: b"\x01", 35: b"\x00",
            2: pack(">i", 12345), 3: pack(">i", 12300), 4: pack(">i", 5500),
            17: pack(">i", 1), 18: pack(">i", 1), 44: pack(">i", 1), 45: pack(">i", 1),
            46: pack(">f", 1.0), 7: pack(">f", 20.5),
        }[number]
        return FieldValue(number, raw, 0, 0)


class CaptureRuntime:
    def __init__(self, fail=False):
        self.settings = ApiSettings()
        self.device = CaptureDevice(fail)
        self.lock = Lock()
        self.closed = 0

    @contextmanager
    def device_session(self):
        with self.lock:
            try:
                yield type("Services", (), {"device": self.device})()
            finally:
                self.closed += 1

    def startup(self): pass
    def shutdown(self): pass


@pytest.fixture
def system(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'phase9.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    db = factory()
    user = User(username="operator", password_hash=hash_password("operator-password-123"), role="OPERATOR")
    driver = Driver(driver_code="D1", full_name="Driver One")
    vehicle = Vehicle(license_plate="ABC-1")
    device = Device(device_code="DEV1", device_name="Test", host="127.0.0.1", port=10000, to_node=250, from_node=254)
    db.add_all([user, driver, vehicle, device]); db.commit()
    session = MeasurementSession(session_code="S1", operator_id=user.id, driver_id=driver.id, vehicle_id=vehicle.id, device_id=device.id)
    db.add(session); db.commit(); session_id = session.id
    db.close()
    runtime = CaptureRuntime()
    app = create_app(runtime=runtime, settings=runtime.settings, db_engine=engine, db_session_factory=factory)
    request = SimpleNamespace(app=SimpleNamespace(state=app.state))
    runtime.startup()
    try:
        yield request, factory, runtime, session_id
    finally:
        runtime.shutdown()
    engine.dispose()


def test_capture_creates_one_snapshot_and_session_can_complete(system):
    request, factory, runtime, sid = system
    admin = AuthUser(id=1, username="admin", role="ADMIN")
    result = capture(sid, request, admin)
    assert result["gross_quantity"] == "123.450000"
    assert runtime.closed == 1
    db = factory()
    assert db.scalar(select(func.count()).select_from(MeasurementSnapshot)) == 1
    assert db.get(MeasurementSession, sid).capture_status == "CAPTURED"
    db.close()
    with pytest.raises(HTTPException) as second:
        capture(sid, request, admin)
    assert second.value.status_code == 409
    assert runtime.device.reads == 13
    assert complete_session(sid, request, admin)["status"] == "COMPLETED"


def test_capture_failure_is_final_and_creates_no_snapshot(system):
    request, factory, runtime, sid = system
    admin = AuthUser(id=1, username="admin", role="ADMIN")
    runtime.device.fail = True
    with pytest.raises(HTTPException) as failed:
        capture(sid, request, admin)
    assert failed.value.status_code == 502
    with pytest.raises(HTTPException) as retry:
        capture(sid, request, admin)
    assert retry.value.status_code == 409
    assert runtime.device.reads == 1
    db = factory()
    assert db.scalar(select(func.count()).select_from(MeasurementSnapshot)) == 0
    assert db.get(MeasurementSession, sid).capture_status == "FAILED"
    db.close()


def test_session_cannot_complete_without_snapshot(system):
    request, _, _, sid = system
    admin = AuthUser(id=1, username="admin", role="ADMIN")
    with pytest.raises(HTTPException) as response:
        complete_session(sid, request, admin)
    assert response.value.status_code == 409


def test_database_health_check_reports_connected(system):
    request, _, _, _ = system
    assert database_health(request)["data"]["database"] == "connected"


def test_concurrent_capture_claim_reads_device_once(system):
    from concurrent.futures import ThreadPoolExecutor
    request, _, runtime, sid = system
    admin = AuthUser(id=1, username="admin", role="ADMIN")
    with ThreadPoolExecutor(max_workers=2) as pool:
        def invoke(_):
            try:
                capture(sid, request, admin)
                return 200
            except HTTPException as exc:
                return exc.status_code
        responses = list(pool.map(invoke, range(2)))
    assert sorted(responses) == [200, 409]
    assert runtime.device.reads == 13


def test_snapshot_unique_constraint(system):
    _, factory, _, sid = system
    db = factory()
    db.add(MeasurementSnapshot(session_id=sid, captured_at=__import__("datetime").datetime.now(), raw_data={}))
    db.commit()
    db.add(MeasurementSnapshot(session_id=sid, captured_at=__import__("datetime").datetime.now(), raw_data={}))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback(); db.close()


def test_jwt_and_password_helpers():
    settings = ApiSettings(jwt_secret_key="a-long-test-secret-for-signing", jwt_access_token_minutes=2)
    encoded = hash_password("correct-horse-battery")
    assert verify_password("correct-horse-battery", encoded)
    assert not verify_password("wrong-password", encoded)
    token, expires = create_access_token(42, settings)
    assert expires == 120
    assert _decode_token(token, settings.jwt_secret_key)["sub"] == "42"
    with pytest.raises(ValueError):
        _decode_token(token + "x", settings.jwt_secret_key)


def test_login_issues_token_and_role_guard_blocks_operator_admin_work(system):
    request, _, _, _ = system
    result = login(LoginRequest(username="operator", password="operator-password-123"), request)
    assert result["role"] == "OPERATOR"
    principal = get_current_user(request, type("Bearer", (), {"scheme": "Bearer", "credentials": result["access_token"]})())
    assert principal.username == "operator"
    with pytest.raises(HTTPException) as forbidden:
        require_roles("ADMIN")(principal)
    assert forbidden.value.status_code == 403


def test_operator_cannot_read_another_operators_measurement_session(system):
    request, _, _, sid = system
    another_operator = AuthUser(id=999, username="other", role="OPERATOR")
    with pytest.raises(HTTPException) as denied:
        read_session(sid, request, another_operator)
    assert denied.value.status_code == 403


def test_session_creation_uses_signed_in_operator_and_validates_references(system):
    request, factory, _, _ = system
    operator = AuthUser(id=1, username="operator", role="OPERATOR")
    created = create_session(
        SessionCreate(session_code="S2", driver_id=1, vehicle_id=1, device_id=1), request, operator,
    )
    assert created["operator_id"] == operator.id
    with pytest.raises(HTTPException) as duplicate:
        create_session(
            SessionCreate(session_code="S1", driver_id=1, vehicle_id=1, device_id=1), request, operator,
        )
    assert duplicate.value.status_code == 409
    assert "session_code" in str(duplicate.value.detail)
    with pytest.raises(HTTPException) as missing:
        create_session(
            SessionCreate(session_code="S3", driver_id=999, vehicle_id=1, device_id=1), request, operator,
        )
    assert missing.value.status_code == 422
    assert "driver_id" in str(missing.value.detail)


def test_swagger_documents_bearer_security_and_role_groups():
    from api.app import create_app
    app = create_app()
    spec = app.openapi()
    assert "HTTPBearer" in spec["components"]["securitySchemes"]
    assert "Measurement Operations" in {tag["name"] for tag in spec["tags"]}
    assert "Device Control" in {tag["name"] for tag in spec["tags"]}
    assert "security" in spec["paths"]["/api/v1/measurements/sessions"]["get"]
    assert "security" not in spec["paths"]["/api/v1/auth/token"]["post"]
