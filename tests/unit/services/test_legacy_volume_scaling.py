import struct
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace

import pytest

from api.config import ApiSettings
from api.runtime import DeviceRuntime
from services.device_service import DeviceService
from services.exceptions import DeviceCommandRejectedError, InvalidDeviceResponseError


class InMemoryLCPClient:
    """Small in-memory LCP stub; it never opens a socket or sends a frame."""

    is_connected = True
    exchange_sequence = 0
    latest_exchange = None

    def __init__(self, field_39: int):
        self.field_39 = field_39

    def send_command(self, request: bytes):
        message_id = request[0]
        if message_id == 0x20:
            field_number = request[1]
            fields = {
                2: struct.pack(">i", 12345),
                3: struct.pack(">i", 10000),
                4: struct.pack(">i", 5500),
                7: struct.pack(">f", 20.5),
                39: bytes((self.field_39,)),
            }
            payload = b"\x00\x00" + fields[field_number]
        elif message_id == 0x00:
            payload = b"\x00\x02SR1000\x00"
        elif message_id == 0x26:
            payload = b"\x00\x00\x01\x02"
        elif message_id == 0x23:
            payload = b"\x00\x00\x00\x00\x00\x00\x00"
        elif message_id == 0x28:
            payload = b"\x00\x00\x00\x00\x00\x00"
        else:
            raise AssertionError(f"Unexpected message ID {message_id:#x}")
        return SimpleNamespace(payload=payload, return_code=0)

    def get_exchanges(self, after_sequence):
        return []


def make_device(field_39: int, client=None) -> DeviceService:
    return DeviceService(client or InMemoryLCPClient(field_39))


@pytest.mark.parametrize(
    ("list_value", "places", "expected"),
    [(0, 2, "123.45"), (1, 1, "1234.5"), (2, 0, "12345")],
)
def test_legacy_device_service_uses_list_14_for_volume_scale(list_value, places, expected):
    measurements = make_device(list_value).get_measurements()

    assert measurements["gross_volume"] == Decimal(expected)
    assert measurements["volume_decimals"] == places
    assert measurements["net_volume"] == Decimal("10000").scaleb(-places)
    assert measurements["flow_rate"] == Decimal("5500").scaleb(-places)


class MockRuntime:
    def __init__(self, field_39: int):
        self.settings = ApiSettings()
        self.client = InMemoryLCPClient(field_39)
        self.services = SimpleNamespace(
            client=self.client,
            device=make_device(field_39, self.client),
        )

    @contextmanager
    def device_session(self):
        yield self.services

    def startup(self):
        pass

    def shutdown(self):
        pass


def legacy_measurements_route(app):
    return next(
        route
        for mounted in app.routes
        for route in getattr(getattr(mounted, "original_router", None), "routes", [mounted])
        if getattr(route, "path", None) == "/api/device/measurements"
    )


@pytest.mark.parametrize(
    ("list_value", "expected"), [(0, "123.45"), (1, "1234.5"), (2, "12345")]
)
def test_legacy_measurements_api_returns_correct_field_39_scaling(list_value, expected):
    from api.app import create_app

    runtime = MockRuntime(list_value)
    response = legacy_measurements_route(
        create_app(runtime=runtime, settings=runtime.settings)
    ).endpoint()

    assert response["success"] is True
    assert response["data"]["gross_volume"] == expected
    assert response["data"]["volume_decimals"] == {0: 2, 1: 1, 2: 0}[list_value]
    assert response["session_closed"] is True


@pytest.mark.parametrize(
    ("list_value", "expected"), [(0, "123.45"), (1, "1234.5"), (2, "12345")]
)
def test_device_runtime_snapshot_uses_correct_field_39_scaling(list_value, expected):
    client = InMemoryLCPClient(list_value)
    device = make_device(list_value, client)
    services = SimpleNamespace(client=client, device=device)

    snapshot = DeviceRuntime(ApiSettings()).collect_dashboard_snapshot(services)

    assert snapshot["measurements"]["gross_volume"] == Decimal(expected)


def test_unknown_field_39_value_is_not_used_as_decimal_exponent():
    with pytest.raises(InvalidDeviceResponseError, match="List 14 value không xác định"):
        make_device(3).get_measurements()


def test_dashboard_treats_rc_38_machine_status_as_warning():
    client = InMemoryLCPClient(0)
    device = make_device(0, client)

    def rejected():
        raise DeviceCommandRejectedError(
            0x23,
            38,
            "Get Machine Status thất bại: Return Code 38 (0x26)",
        )

    device.get_machine_status = rejected
    services = SimpleNamespace(
        client=client,
        device=device,
        transactions=SimpleNamespace(
            get_last_delivery_details=lambda: None,
        ),
    )

    snapshot = DeviceRuntime(ApiSettings()).collect_dashboard_snapshot(services)

    assert snapshot["machine_status"] is None
    assert any(
        warning["code"] == "MACHINE_STATUS_UNAVAILABLE"
        for warning in snapshot["warnings"]
    )


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (b"\x00\x00", (0, 0)),
        (b"\x00\x01\x02", (1, 2)),
        (b"\x00\x00\x01\x02", (1, 2)),
    ],
)
def test_get_version_accepts_supported_short_and_full_responses(payload, expected):
    client = InMemoryLCPClient(0)

    def send_version(request):
        assert request == b"\x26"
        return SimpleNamespace(payload=payload, return_code=0)

    client.send_command = send_version
    version = make_device(0, client).get_version()

    assert (version.major, version.minor) == expected
