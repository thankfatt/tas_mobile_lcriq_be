"""Dispatcher books a trip; bay operator accepts it and drives preset/start/end/capture."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from struct import pack
from threading import Lock
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from api.app import create_app
from api.config import ApiSettings
from database.base import Base
from entities import Device, Driver, User, Vehicle
from security.jwt import create_access_token, hash_password
from services.models import DeliveryCommandResult, DeliveryStatus, FieldValue

DELIVERY_ACTIVE = 0x0008


class FakeDelivery:
    def __init__(self):
        self.calls = []
        self.next_state = {}

    def _result(self, name, ok_state):
        state = self.next_state.get(name, ok_state)
        return DeliveryCommandResult(state == ok_state, state, f"{name} -> {state}")

    def set_preset(self, value, field_number):
        self.calls.append(("set_preset", Decimal(value), field_number))
        return self._result("set_preset", "PRESET_SET")

    def start_delivery(self, preset_value, preset_field):
        self.calls.append(("start", preset_value, preset_field))
        return self._result("start", "ACTIVE")

    def end_delivery(self):
        self.calls.append(("end",))
        return self._result("end", "COMPLETED")


class FakeDevice:
    def __init__(self, runtime):
        self.runtime = runtime

    def get_delivery_status(self):
        self.runtime.status_reads += 1
        return DeliveryStatus(0, 0x11, 0, self.runtime.delivery_code)

    def get_field(self, number):
        raw = {
            39: b"\x00", 38: b"\x01", 41: b"\x01", 35: b"\x00",
            2: pack(">i", 500000), 3: pack(">i", 498000), 4: pack(">i", 0),
            17: pack(">i", 1), 18: pack(">i", 1), 44: pack(">i", 1), 45: pack(">i", 1),
            46: pack(">f", 1.0), 7: pack(">f", 25.0),
        }[number]
        return FieldValue(number, raw, 0, 0)


class FakeRuntime:
    def __init__(self):
        self.settings = ApiSettings(jwt_secret_key="test-secret-for-trip-registration")
        self.delivery = FakeDelivery()
        self.lock = Lock()
        self.unknown = []
        self.delivery_code = 0
        self.status_reads = 0

    @contextmanager
    def device_session(self):
        with self.lock:
            yield SimpleNamespace(delivery=self.delivery, device=FakeDevice(self))

    def mark_command_outcome_unknown(self, message): self.unknown.append(message)
    def get_status(self): return {"connection_state": "DISCONNECTED"}
    def startup(self): pass
    def shutdown(self): pass


@pytest.fixture
def demo(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'trip.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    db = factory()
    users = {
        role: User(username=role.lower(), password_hash=hash_password("password-1234567"), role=role)
        for role in ("ADMIN", "OPERATOR", "DISPATCHER")
    }
    second_operator = User(username="operator2", password_hash=hash_password("password-1234567"), role="OPERATOR")
    db.add_all([*users.values(), second_operator,
                Driver(driver_code="D1", full_name="Tài xế A"), Vehicle(license_plate="51C-12345"),
                Device(device_code="BAY1", device_name="Giàn 1", host="127.0.0.1", port=10000, to_node=250, from_node=254)])
    db.commit()
    ids = {role: user.id for role, user in users.items()}
    ids["OPERATOR2"] = second_operator.id
    db.close()
    runtime = FakeRuntime()
    app = create_app(runtime=runtime, settings=runtime.settings, db_engine=engine, db_session_factory=factory)

    def headers(role):
        token, _ = create_access_token(ids[role], runtime.settings)
        return {"Authorization": f"Bearer {token}"}

    with TestClient(app) as client:
        yield client, headers, runtime, ids
    engine.dispose()


def register(client, headers, quantity="5000"):
    response = client.post("/api/v1/measurements/registrations", headers=headers("DISPATCHER"),
                           json={"driver_id": 1, "vehicle_id": 1, "target_quantity": quantity,
                                 "target_quantity_unit": "litre"})
    assert response.status_code == 201, response.text
    return response.json()


def test_dispatcher_registers_trip_with_default_device(demo):
    client, headers, _, ids = demo
    session = register(client, headers)
    assert session["status"] == "REGISTERED"
    assert session["registered_by"] == ids["DISPATCHER"]
    assert session["device_id"] == 1
    assert session["delivery_step"] == "NONE"
    assert session["session_code"].startswith("DK-")
    mine = client.get("/api/v1/measurements/sessions", headers=headers("DISPATCHER")).json()["items"]
    assert [row["id"] for row in mine] == [session["id"]]
    # Bay operators see every pending booking.
    pending = client.get("/api/v1/measurements/sessions?status=REGISTERED", headers=headers("OPERATOR")).json()["items"]
    assert [row["id"] for row in pending] == [session["id"]]


def test_dispatcher_cannot_touch_device_or_bay_steps(demo):
    client, headers, runtime, _ = demo
    sid = register(client, headers)["id"]
    h = headers("DISPATCHER")
    for path in (f"/api/v1/measurements/sessions/{sid}/accept",
                 f"/api/v1/measurements/sessions/{sid}/load-preset",
                 f"/api/v1/measurements/sessions/{sid}/capture"):
        assert client.post(path, headers=h).status_code == 403
    assert client.post("/api/delivery/start", headers=h, json={}).status_code == 403
    assert client.get("/api/v1/dashboard", headers=h).status_code == 403
    assert runtime.delivery.calls == []
    # Operators cannot book trips.
    assert client.post("/api/v1/measurements/registrations", headers=headers("OPERATOR"),
                       json={"driver_id": 1, "vehicle_id": 1, "target_quantity": "1"}).status_code == 403


def test_only_one_operator_can_accept_a_booking(demo):
    client, headers, _, ids = demo
    sid = register(client, headers)["id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(
            lambda role: client.post(f"/api/v1/measurements/sessions/{sid}/accept", headers=headers(role)).status_code,
            ("OPERATOR", "OPERATOR2"),
        ))
    assert sorted(codes) == [200, 409]


def test_steps_must_follow_order(demo):
    client, headers, runtime, _ = demo
    sid = register(client, headers)["id"]
    h = headers("OPERATOR")
    base = f"/api/v1/measurements/sessions/{sid}"
    assert client.post(f"{base}/load-preset", headers=h).status_code == 409  # still REGISTERED: accept first
    assert client.post(f"{base}/accept", headers=h).status_code == 200
    assert client.post(f"{base}/start", headers=h).status_code == 409
    assert client.post(f"{base}/end", headers=h).status_code == 409
    assert client.post(f"{base}/capture", headers=h).status_code == 409
    assert runtime.delivery.calls == []


def test_full_demo_flow(demo):
    client, headers, runtime, ids = demo
    sid = register(client, headers, quantity="5000.5")["id"]
    h = headers("OPERATOR")
    base = f"/api/v1/measurements/sessions/{sid}"

    accepted = client.post(f"{base}/accept", headers=h).json()
    assert (accepted["status"], accepted["operator_id"]) == ("IN_PROGRESS", ids["OPERATOR"])

    for step, expected in (("load-preset", "PRESET_LOADED"), ("start", "STARTED"), ("end", "ENDED")):
        body = client.post(f"{base}/{step}", headers=h).json()
        assert body["success"] is True, body
        assert body["session"]["delivery_step"] == expected
    assert runtime.delivery.calls == [
        ("set_preset", Decimal("5000.5"), 5), ("start", None, 5), ("end",),
    ]

    snapshot = client.post(f"{base}/capture", headers=h)
    assert snapshot.status_code == 200, snapshot.text
    assert snapshot.json()["gross_quantity"] == "5000.000000"
    completed = client.post(f"{base}/complete", headers=h).json()
    assert completed["status"] == "COMPLETED"
    # The dispatcher follows the result of their booking.
    assert client.get(base, headers=headers("DISPATCHER")).json()["status"] == "COMPLETED"


def test_failed_device_command_does_not_advance_step(demo):
    client, headers, runtime, _ = demo
    sid = register(client, headers)["id"]
    h = headers("OPERATOR")
    base = f"/api/v1/measurements/sessions/{sid}"
    client.post(f"{base}/accept", headers=h)
    runtime.delivery.next_state["set_preset"] = "UNKNOWN"
    body = client.post(f"{base}/load-preset", headers=h).json()
    assert body["success"] is False
    assert body["session"]["delivery_step"] == "NONE"
    assert runtime.unknown  # recorded, never retried
    assert len(runtime.delivery.calls) == 1


def test_dispatcher_edits_and_cancels_only_before_acceptance(demo):
    client, headers, _, _ = demo
    sid = register(client, headers)["id"]
    d = headers("DISPATCHER")
    base = f"/api/v1/measurements/sessions/{sid}"
    assert client.patch(base, headers=d, json={"target_quantity": "4000"}).json()["target_quantity"] == "4000.000000"
    client.post(f"{base}/accept", headers=headers("OPERATOR"))
    assert client.patch(base, headers=d, json={"target_quantity": "3000"}).status_code == 409
    assert client.post(f"{base}/cancel", headers=d).status_code == 409

    other = register(client, headers)["id"]
    assert client.post(f"/api/v1/measurements/sessions/{other}/cancel", headers=d).json()["status"] == "CANCELLED"


def _to_preset_loaded(client, headers):
    sid = register(client, headers)["id"]
    h = headers("OPERATOR")
    base = f"/api/v1/measurements/sessions/{sid}"
    assert client.post(f"{base}/accept", headers=h).status_code == 200
    assert client.post(f"{base}/load-preset", headers=h).json()["session"]["delivery_step"] == "PRESET_LOADED"
    return base, h


def test_unconfirmed_start_is_synced_from_device(demo):
    client, headers, runtime, _ = demo
    base, h = _to_preset_loaded(client, headers)
    # Start reached the device but was not confirmed within the window.
    runtime.delivery.next_state["start"] = "QUEUED"
    runtime.delivery_code = DELIVERY_ACTIVE
    body = client.post(f"{base}/start", headers=h).json()
    assert body["success"] is False
    assert body["session"]["delivery_step"] == "STARTED"
    assert body["device"]["delivery_active"] is True
    assert body["device"]["flow_active"] is False


def test_end_from_stuck_preset_loaded_when_device_is_active(demo):
    client, headers, runtime, _ = demo
    base, h = _to_preset_loaded(client, headers)
    runtime.delivery_code = DELIVERY_ACTIVE  # Start ran on the device; web still says PRESET_LOADED
    body = client.post(f"{base}/end", headers=h).json()
    assert body["success"] is True
    assert body["session"]["delivery_step"] == "ENDED"
    assert runtime.delivery.calls[-1] == ("end",)


def test_end_sends_nothing_when_device_has_no_open_delivery(demo):
    client, headers, runtime, _ = demo
    base, h = _to_preset_loaded(client, headers)
    response = client.post(f"{base}/end", headers=h)
    assert response.status_code == 409
    assert all(call[0] != "end" for call in runtime.delivery.calls)
    assert client.get(base, headers=h).json()["delivery_step"] == "PRESET_LOADED"


def test_sync_endpoint_follows_device_and_sends_no_command(demo):
    client, headers, runtime, _ = demo
    base, h = _to_preset_loaded(client, headers)
    calls = len(runtime.delivery.calls)
    body = client.post(f"{base}/sync", headers=h).json()
    assert body["changed"] is False and body["session"]["delivery_step"] == "PRESET_LOADED"
    runtime.delivery_code = DELIVERY_ACTIVE  # Start pressed on the device panel
    body = client.post(f"{base}/sync", headers=h).json()
    assert body["changed"] is True and body["session"]["delivery_step"] == "STARTED"
    runtime.delivery_code = 0  # End pressed on the device panel
    body = client.post(f"{base}/sync", headers=h).json()
    assert body["session"]["delivery_step"] == "ENDED"
    assert len(runtime.delivery.calls) == calls
    assert client.post(f"{base}/sync", headers=headers("DISPATCHER")).status_code == 403
