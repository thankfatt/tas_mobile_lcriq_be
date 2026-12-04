from contextlib import contextmanager
from struct import pack
from types import SimpleNamespace

import pytest

from api.app import create_app
from api.config import ApiSettings
from lcp.exceptions import LCPConnectionError
from services.models import FieldValue


class MockDevice:
    def __init__(self, fail_on=None):
        self.fail_on = fail_on

    def get_field(self, field_number):
        if field_number == self.fail_on:
            raise LCPConnectionError("mocked transport failure")
        values = {
            39: b"\x00", 38: b"\x01", 41: b"\x01", 35: b"\x00",
            2: pack(">i", 12345), 3: pack(">i", 12300),
            4: pack(">i", 5500), 17: pack(">i", 10282320),
            18: pack(">i", 0), 44: pack(">i", 12345),
            45: pack(">i", 12300), 46: pack(">f", 25.125),
            7: pack(">f", 20.5),
        }
        return FieldValue(field_number, values[field_number], 0, 0)


class MockRuntime:
    def __init__(self, fail_on=None):
        self.settings = ApiSettings()
        self.fail_on = fail_on
        self.sessions_opened = 0
        self.sessions_closed = 0

    @contextmanager
    def device_session(self):
        self.sessions_opened += 1
        try:
            yield SimpleNamespace(device=MockDevice(self.fail_on))
        finally:
            self.sessions_closed += 1

    def startup(self):
        pass

    def shutdown(self):
        pass


def measurement_route(app):
    return next(
        route
        for mounted in app.routes
        for route in getattr(getattr(mounted, "original_router", None), "routes", [mounted])
        if getattr(route, "path", None) == "/api/v1/device/measurements"
    )


def test_measurement_api_contract_and_session_close_with_mock():
    runtime = MockRuntime()
    app = create_app(runtime=runtime, settings=runtime.settings)
    body = measurement_route(app).endpoint()

    assert body["success"] is True
    assert "gross_count" in body["data"]
    assert body["data"]["gross_count"]["value"] == "123.45"
    assert body["data"]["flow_rate"]["displayValue"] == "55.00 litre/minute"
    assert body["data"]["temperature"]["displayValue"] == "20.5 °C"
    assert body["data"]["density"]["status"] == "UNKNOWN"
    assert body["data"]["raw_density_temperature"]["status"] == "UNKNOWN"
    assert body["meta"]["data_quality"] == "PARTIAL"
    assert body["meta"]["session_closed"] is True
    assert runtime.sessions_opened == runtime.sessions_closed == 1


def test_measurement_api_closes_mock_session_when_transport_error_escapes():
    runtime = MockRuntime(fail_on=39)
    app = create_app(runtime=runtime, settings=runtime.settings)
    with pytest.raises(LCPConnectionError):
        measurement_route(app).endpoint()
    assert runtime.sessions_opened == runtime.sessions_closed == 1
