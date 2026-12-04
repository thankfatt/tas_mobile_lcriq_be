from contextlib import contextmanager
from types import SimpleNamespace

from api.app import create_app
from api.config import ApiSettings
from services.models import MachineStatus


class MockDevice:
    def get_machine_status(self):
        return MachineStatus(0, 0x21, 0, 0x0400, 0)


class MockRuntime:
    def __init__(self):
        self.settings = ApiSettings()
        self.sessions_opened = 0
        self.sessions_closed = 0

    @contextmanager
    def device_session(self):
        self.sessions_opened += 1
        try:
            yield SimpleNamespace(device=MockDevice())
        finally:
            self.sessions_closed += 1

    def startup(self):
        pass

    def shutdown(self):
        pass


def test_status_api_reports_request_flags_and_decoded_printer_without_tcp():
    runtime = MockRuntime()
    app = create_app(runtime=runtime, settings=runtime.settings)
    route = next(
        route
        for mounted in app.routes
        for route in getattr(getattr(mounted, "original_router", None), "routes", [mounted])
        if getattr(route, "path", None) == "/api/v1/device/status"
    )
    body = route.endpoint()
    assert body["success"] is True
    assert body["data"]["delivery_state"]["value"] == "IDLE"
    assert body["data"]["delivery_requests"]["end_request"] is True
    assert body["data"]["printer_status"]["value"] == 0
    assert body["data"]["printer_status"]["raw"] == 0
    assert body["data"]["printer_status"]["status"] == "OK"
    assert all(value is False for value in body["data"]["printer_status"]["flags"].values())
    assert body["meta"]["session_closed"] is True
    assert runtime.sessions_opened == runtime.sessions_closed == 1
