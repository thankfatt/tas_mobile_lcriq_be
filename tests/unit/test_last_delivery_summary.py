from contextlib import contextmanager
from types import SimpleNamespace
import struct

from fastapi.testclient import TestClient

from api.app import create_app
from api.config import ApiSettings
from services.coordinator import DeviceOperationCoordinator
from services.exceptions import DeviceCommandRejectedError
from services.models import DeliveryCommandResult, FieldValue, MachineStatus
from services.transaction_service import TransactionService


class FakeDevice:
    def __init__(self):
        self.fields = {
            0: b"\x02",
            1: b"SKU-42\x00",
            2: (2500).to_bytes(4, "big", signed=True),
            3: b"\x00\x00\x00\x00",
            4: b"\x00\x00\x00\x00",
            5: b"\x00\x00\x00\x00",
            6: b"\x00\x00\x00\x00",
            7: struct.pack(">f", 21.5),
            11: b"Product descriptor\x00",
            13: b"\x00\x00\x00\x00",
            14: b"\x00\x00\x00\x00",
            17: (12500).to_bytes(4, "big", signed=True),
            18: b"\x00\x00\x00\x00",
            22: (123).to_bytes(4, "big", signed=True),
            27: b"\x00",
            35: b"\x00",
            38: b"\x01",
            39: b"\x00",
            41: b"\x01",
            44: b"\x00\x00\x00\x00",
            45: b"\x00\x00\x00\x00",
            46: b"\x00\x00\x00\x00",
            80: b"DC7AA9E83B\x00",
            89: b"2026-03-01 10:00:00\x00",
            90: b"2026-03-01 10:05:00\x00",
            100: (10000).to_bytes(4, "big", signed=True),
            126: (1200).to_bytes(4, "big", signed=True),
            128: b"\x01",
            129: struct.pack(">f", 20.25),
        }
        self.extended_fields = {262: (5000).to_bytes(4, "big", signed=True)}

    def get_field(self, number):
        return FieldValue(number, self.fields[number], 0, 0)

    def get_extended_field(self, number):
        return FieldValue(number, self.extended_fields[number], 0, 0)

    def get_volume_decimals(self):
        return 2

    def get_machine_status(self):
        return MachineStatus(0, 0, 0, 0, 0)


class ConnectedClient:
    is_connected = True
    latest_exchange = None


class FakeDelivery:
    def __init__(self):
        self.start_calls = 0
        self.result = DeliveryCommandResult(True, "ACTIVE", "Started")

    def start_delivery(self, preset_value=None, preset_field=5):
        self.start_calls += 1
        return self.result


class MissingDescriptorDevice(FakeDevice):
    def get_field(self, number):
        if number == 11:
            raise DeviceCommandRejectedError(0x20, 67, "Field 11 unavailable")
        return super().get_field(number)


class RuntimeStub:
    settings = ApiSettings()

    def __init__(self):
        device = FakeDevice()
        self.services = SimpleNamespace(
            device=device,
            delivery=FakeDelivery(),
            transactions=TransactionService(
                ConnectedClient(),
                DeviceOperationCoordinator(),
                device,
            ),
        )
        self.opened = 0
        self.closed = 0
        self.device_id = None

    @contextmanager
    def device_session(self):
        self.opened += 1
        try:
            yield self.services
        finally:
            self.closed += 1

    def startup(self):
        pass

    def shutdown(self):
        pass

    def set_device_id(self, device_id):
        self.device_id = device_id

    def mark_command_outcome_unknown(self, message):
        self.command_outcome_unknown = message


def test_last_delivery_summary_scales_and_marks_unverified_mappings():
    device = FakeDevice()
    summary = TransactionService(
        ConnectedClient(),
        DeviceOperationCoordinator(),
        device,
    ).get_last_delivery_summary()

    assert summary["gross_quantity"]["value"] == 50
    assert summary["gross_start_reading"]["value"] == 100
    assert summary["gross_end_reading"]["value"] == 125
    assert summary["gross_end_reading"]["status"] == "UNKNOWN"
    assert summary["average_flow_rate"]["value"] == 12
    assert summary["average_flow_rate"]["unit"] == "litre"
    assert "time base UNKNOWN" in summary["average_flow_rate"]["displayValue"]
    assert summary["average_temperature"]["value"] == 20.25
    assert summary["product_code"]["value"] == "SKU-42"
    assert summary["product_descriptor"]["value"] == "Product descriptor"
    assert summary["product_name"]["value"] is None
    assert summary["product_name"]["status"] == "UNKNOWN"


def test_unavailable_optional_product_descriptor_does_not_hide_other_fields():
    summary = TransactionService(
        ConnectedClient(),
        DeviceOperationCoordinator(),
        MissingDescriptorDevice(),
    ).get_last_delivery_summary()

    assert summary["sale_number"]["value"] == 123
    assert summary["product_descriptor"]["status"] == "UNKNOWN"
    assert any(warning["sourceField"] == 11 for warning in summary["warnings"])


def test_mobile_dashboard_collects_data_in_one_session():
    runtime = RuntimeStub()
    app = create_app(runtime, runtime.settings)
    route = next(
        route
        for mounted in app.routes
        for route in getattr(getattr(mounted, "original_router", None), "routes", [mounted])
        if getattr(route, "path", None) == "/api/v1/device/dashboard"
    )

    response = route.endpoint()

    assert response["success"] is True
    assert response["data"]["measurements"]["temperature"]["value"] == 21.5
    assert response["data"]["last_delivery"]["gross_quantity"]["value"] == "50.00"
    assert response["meta"]["session_closed"] is True
    assert runtime.opened == runtime.closed == 1


def test_dashboard_serial_is_returned_and_request_is_persisted(tmp_path):
    runtime = RuntimeStub()
    settings = ApiSettings(log_database_path=str(tmp_path / "logs.sqlite3"))
    app = create_app(runtime, settings)

    with TestClient(app) as client:
        response = client.get("/api/v1/device/dashboard")
        system = client.get(
            "/api/v1/logs/system",
            params={"device_id": "DC7AA9E83B"},
        )
        device = client.get(
            "/api/v1/logs/device",
            params={"device_id": "DC7AA9E83B"},
        )

    assert response.status_code == 200
    assert response.json()["data"]["device_id"] == "DC7AA9E83B"
    assert runtime.device_id == "DC7AA9E83B"
    assert system.json()["data"][0]["message"] == (
        "GET /api/v1/device/dashboard -> HTTP 200"
    )
    assert device.json()["data"][0]["action"] == "GET /api/v1/device/dashboard"


def test_repeated_delivery_command_id_does_not_send_twice(tmp_path):
    runtime = RuntimeStub()
    settings = ApiSettings(log_database_path=str(tmp_path / "logs.sqlite3"))
    app = create_app(runtime, settings)
    command = {
        "command_id": "94dfc7a2-c334-40ab-8c50-08381d0af021",
        "preset_field": 5,
    }

    with TestClient(app) as client:
        client.get("/api/v1/device/dashboard")
        first = client.post("/api/delivery/start", json=command)
        replay = client.post("/api/delivery/start", json=command)

    assert first.status_code == 200
    assert replay.status_code == 200
    assert first.json()["command_id"] == command["command_id"]
    assert replay.json()["idempotent_replay"] is True
    assert runtime.services.delivery.start_calls == 1


def test_unknown_command_is_not_resent_after_backend_restart(tmp_path):
    database_path = str(tmp_path / "logs.sqlite3")
    command = {"command_id": "94dfc7a2-c334-40ab-8c50-08381d0af021"}
    first_runtime = RuntimeStub()
    first_runtime.services.delivery.result = DeliveryCommandResult(
        False,
        "UNKNOWN",
        "No confirmation",
    )
    first_app = create_app(
        first_runtime,
        ApiSettings(log_database_path=database_path),
    )

    with TestClient(first_app) as client:
        client.get("/api/v1/device/dashboard")
        first = client.post("/api/delivery/start", json=command)
        replay = client.post("/api/delivery/start", json=command)

    restarted_runtime = RuntimeStub()
    restarted_app = create_app(
        restarted_runtime,
        ApiSettings(log_database_path=database_path),
    )
    with TestClient(restarted_app) as client:
        client.get("/api/v1/device/dashboard")
        after_restart = client.post("/api/delivery/start", json=command)

    assert first.json()["state"] == "UNKNOWN"
    assert replay.json()["idempotent_replay"] is True
    assert after_restart.json()["idempotent_replay"] is True
    assert restarted_runtime.services.delivery.start_calls == 0
