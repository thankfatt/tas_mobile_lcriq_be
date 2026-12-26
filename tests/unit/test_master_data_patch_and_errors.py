"""HTTP-level checks for master-data PATCH validation, error codes and preset errors."""

from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from api.app import create_app, _persist_operator_record
from api.config import ApiSettings
from database.base import Base
from entities import Device, Driver, Operator, OperatorOrder, Record, User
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

    def set_product_number(self, product_id):
        self.product_id = product_id
        return SimpleNamespace(
            raw=bytes((product_id - 1,)),
            return_code=0,
            device_status=0,
        )


class PresetRuntime:
    def __init__(self):
        self.settings = ApiSettings(jwt_secret_key="test-secret-for-patch-and-error-tests")
        self.client = FakeClient()
        self.device = FakeDeviceService()
        self.delivery = DeliveryService(self.client, self.device, DeviceOperationCoordinator())
        self.operator_setup = None

    @contextmanager
    def device_session(self):
        yield SimpleNamespace(delivery=self.delivery, device=self.device, client=self.client)

    def mark_command_outcome_unknown(self, _message): pass
    def get_status(self): return {"connection_state": "DISCONNECTED"}
    def set_operator_setup(self, operator_id, order_id, operator_code, operator_name):
        self.operator_setup = {
            "operator_id": operator_id,
            "order_id": order_id,
            "operator_code": operator_code,
            "operator_name": operator_name,
        }
    def get_operator_setup(self):
        return dict(self.operator_setup) if self.operator_setup else None
    def clear_operator_setup(self):
        self.operator_setup = None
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
    db.add(Operator(operator_code="OP1", full_name="Operator One", is_active=True))
    db.flush()
    operator_model = db.scalar(select(Operator).where(Operator.operator_code == "OP1"))
    db.add(OperatorOrder(
        order_code="ORDER1",
        operator_id=operator_model.id,
        product_id=16,
        available_amount=Decimal("100.000"),
        total_amount=Decimal("200.000"),
        status="PENDING",
    ))
    db.commit()
    ids = SimpleNamespace(admin=admin.id, operator=operator.id, operator_card=operator_model.id)
    db.close()
    runtime = PresetRuntime()
    runtime.db_session_factory = factory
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


def test_rfid_scan_operator_returns_404_for_unknown_operator(api):
    client, _, _ = api
    response = client.post("/api/rfid/scan", json={
        "epc": "OP-UNKNOWN",
        "isOperator": True,
        "timestamp": "2026-12-19T10:00:00",
    })
    assert response.status_code == 404


def test_rfid_scan_accepts_legacy_is_operator_string(api):
    client, _, _ = api
    response = client.post("/api/rfid/scan", json={
        "epc": "UNKNOWN",
        "isOperator": "1",
        "timestamp": "2026-12-19T10:00:00",
    })
    assert response.status_code == 404


def test_rfid_scan_ignores_test_and_other_app_metadata(api):
    client, _, _ = api
    response = client.post("/api/rfid/scan", json={
        "epc": "UNKNOWN",
        "isOperator": False,
        "rssi": -52,
        "antenna": 1,
        "timestamp": "2026-12-23T09:00:00.000",
        "deviceId": "android-rfid-01",
        "reader": "RFD4031",
        "test": True,
        "count": 1,
    })
    assert response.status_code == 404


def test_rfid_scan_operator_applies_product_id_minus_one(api):
    client, _, runtime = api
    response = client.post("/api/rfid/scan", json={
        "epc": "OP1",
        "isOperator": True,
        "timestamp": "2026-12-23T09:00:00",
    })

    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "OPERATOR_SETUP"
    assert body["operator_order"]["product_id"] == 16
    assert body["setup"]["product_id"]["value"] == 16
    assert body["setup"]["product_id"]["field_value"] == 15
    assert runtime.device.product_id == 16


def test_persist_operator_record_deducts_order_amounts(api):
    client, _, runtime = api
    scan = client.post("/api/rfid/scan", json={
        "epc": "OP1",
        "isOperator": True,
        "timestamp": "2026-12-23T09:00:00",
    })
    assert scan.status_code == 200

    latest = SimpleNamespace(
        sale_number=123,
        product_number=15,
        start_time="2026-12-23 09:00:00",
        finish_time="2026-12-23 09:10:00",
        gross_quantity=Decimal("25.125"),
        net_quantity=Decimal("24.900"),
    )
    result = _persist_operator_record(
        runtime.db_session_factory,
        runtime,
        latest,
    )

    assert result["sale_number"] == 123
    db = runtime.db_session_factory()
    try:
        order = db.scalar(select(OperatorOrder).where(OperatorOrder.order_code == "ORDER1"))
        assert Decimal(str(order.available_amount)) == Decimal("74.875")
        assert Decimal(str(order.total_amount)) == Decimal("174.875")
        record = db.scalar(select(Record).where(Record.sale_number == 123))
        assert record is not None
        assert Decimal(str(record.gross_quantity)) == Decimal("25.125")
    finally:
        db.close()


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
