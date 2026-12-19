"""HTTP-level checks for master-data PATCH validation, error codes and preset errors."""

from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from api.app import create_app
from api.config import ApiSettings
from database.base import Base
from entities import Device, Driver, User
from security.jwt import create_access_token, hash_password
from services.coordinator import DeviceOperationCoordinator
from services.delivery_service import DeliveryService
from services.models import DeliveryStatus


class FakeClient:
    is_connected = True

    def __init__(self):
        self.sent = []

    def send_command(self, payload):
        self.sent.append(payload)
        raise AssertionError("no command may be sent when the preset is invalid")


class FakeDeviceService:
    """Idle device whose Field 39 allows two decimal places."""

    def get_delivery_status(self):
        return DeliveryStatus(0, 0, 0, 0)

    def get_volume_decimals(self):
        return 2


class PresetRuntime:
    def __init__(self):
        self.settings = ApiSettings(jwt_secret_key="test-secret-for-patch-and-error-tests")
        self.client = FakeClient()
        self.delivery = DeliveryService(self.client, FakeDeviceService(), DeviceOperationCoordinator())

    @contextmanager
    def device_session(self):
        yield SimpleNamespace(delivery=self.delivery, client=self.client)

    def mark_command_outcome_unknown(self, _message): pass
    def get_status(self): return {"connection_state": "DISCONNECTED"}
    def startup(self): pass
    def shutdown(self): pass


@pytest.fixture
def api(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'patch.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    db = factory()
    admin = User(username="admin", password_hash=hash_password("admin-password-123"), role="ADMIN")
    operator = User(username="op", password_hash=hash_password("operator-password-123"), role="OPERATOR")
    db.add_all([
        admin, operator,
        Driver(driver_code="D1", full_name="Driver One"),
        Driver(driver_code="D2", full_name="Driver Two"),
        Device(device_code="DEV1", device_name="Test", host="127.0.0.1", port=10000, to_node=250, from_node=254),
    ])
    db.commit()
    ids = SimpleNamespace(admin=admin.id, operator=operator.id)
    db.close()
    runtime = PresetRuntime()
    app = create_app(runtime=runtime, settings=runtime.settings, db_engine=engine, db_session_factory=factory)
    token, _ = create_access_token(ids.admin, runtime.settings)
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {token}"
        yield client, ids, runtime
    engine.dispose()


def test_status_patch_rejects_string_false_instead_of_activating(api):
    client, ids, _ = api
    response = client.patch("/api/v1/drivers/1/status", json={"is_active": "false"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert client.get("/api/v1/drivers/1").json()["is_active"] is True

    response = client.patch("/api/v1/drivers/1/status", json={"is_active": False})
    assert response.status_code == 200
    assert response.json()["is_active"] is False


def test_rfid_scan_toggles_driver_in_and_out(api):
    client, _, _ = api
    first = client.post("/api/rfid/scan", json={
        "epc": "D1",
        "rssi": -52,
        "antenna": 1,
        "timestamp": "2026-12-19T10:00:00",
        "deviceId": "android-rfid-01",
        "reader": "RFD4031-G10B700-US",
    })
    assert first.status_code == 200
    assert first.json()["action"] == "IN"
    assert first.json()["driver"]["driver_code"] == "D1"

    status = client.get("/api/v1/rfid/drivers/status")
    assert status.status_code == 200
    assert len(status.json()["items"]) == 1

    second = client.post("/api/rfid/scan", json={
        "epc": "D1",
        "timestamp": "2026-12-19T10:45:00",
    })
    assert second.status_code == 200
    assert second.json()["action"] == "OUT"

    status = client.get("/api/v1/rfid/drivers/status")
    assert status.status_code == 200
    assert status.json()["items"] == []
    history = client.get("/api/v1/rfid/drivers/history")
    assert history.status_code == 200
    assert len(history.json()["items"]) == 1
    assert history.json()["items"][0]["history"]["status"] == "OUT"
    assert history.json()["items"][0]["history"]["duration_minutes"] == 45


def test_rfid_scan_returns_404_for_unknown_epc(api):
    client, _, _ = api
    response = client.post("/api/rfid/scan", json={"epc": "UNKNOWN", "timestamp": "2026-12-19T10:00:00"})
    assert response.status_code == 404


def test_patch_applies_create_rules_and_rejects_unknown_or_null_fields(api):
    client, _, _ = api
    assert client.patch("/api/v1/devices/1", json={"port": 99999}).status_code == 422
    assert client.patch("/api/v1/devices/1", json={"to_node": 999}).status_code == 422
    assert client.patch("/api/v1/devices/1", json={"device_name": None}).status_code == 422
    assert client.patch("/api/v1/devices/1", json={"unknown": 1}).status_code == 422
    assert client.patch("/api/v1/devices/1", json={}).status_code == 422
    assert client.patch("/api/v1/users/2", json={"role": "ROOT"}).status_code == 422

    response = client.patch("/api/v1/devices/1", json={"port": 10001, "device_name": "Renamed"})
    assert response.status_code == 200
    assert (response.json()["port"], response.json()["device_name"]) == (10001, "Renamed")


def test_admin_cannot_lock_out_own_account_but_can_manage_others(api):
    client, ids, _ = api
    for path, body in (
        (f"/api/v1/users/{ids.admin}/status", {"is_active": False}),
        (f"/api/v1/users/{ids.admin}", {"role": "OPERATOR"}),
        (f"/api/v1/users/{ids.admin}", {"is_active": False}),
    ):
        response = client.patch(path, json=body)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "CONFLICT"
    assert client.patch(f"/api/v1/users/{ids.admin}", json={"full_name": "Admin"}).status_code == 200
    assert client.patch(f"/api/v1/users/{ids.operator}/status", json={"is_active": False}).status_code == 200


def test_http_errors_carry_status_specific_codes(api):
    client, _, _ = api
    missing = client.get("/api/v1/drivers/999")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"
    unauthenticated = client.get("/api/v1/drivers", headers={"Authorization": ""})
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "UNAUTHORIZED"


def test_list_is_newest_first(api):
    client, _, _ = api
    codes = [row["driver_code"] for row in client.get("/api/v1/drivers").json()["items"]]
    assert codes == ["D2", "D1"]


def test_preset_with_too_many_decimals_is_422_and_sends_nothing(api):
    client, _, runtime = api
    response = client.post("/api/delivery/preset", json={"value": "12.345", "field_number": 5})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_PRESET_VALUE"
    response = client.post("/api/delivery/start", json={"preset_value": "12.345"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_PRESET_VALUE"
    assert runtime.client.sent == []
