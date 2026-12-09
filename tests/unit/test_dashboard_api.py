from contextlib import contextmanager
from types import SimpleNamespace

from api.app import create_app
from api.config import ApiSettings


class DashboardRuntime:
    def __init__(self):
        self.settings = ApiSettings()
        self.published = False

    @contextmanager
    def device_session(self):
        yield SimpleNamespace()

    def collect_dashboard_snapshot(self, _services):
        return {
            "identity": {"product_id": 2, "product_name": "LCR.iQ"},
            "firmware": {"major": 1, "minor": 7},
            "machine_status": {"return_code": 0},
            "measurements": {
                "gross_volume": 100.25, "net_volume": 98.5,
                "flow_rate": 4.2, "temperature": 22.5,
            },
            "delivery_status": {"delivery_status": 1, "delivery_code": 2},
            "warnings": [],
        }

    def _publish_snapshot(self, _snapshot):
        self.published = True

    def get_status(self):
        return {"connection_state": "DISCONNECTED", "stale": False}

    def startup(self): pass
    def shutdown(self): pass


def test_dashboard_showcase_has_requested_groups_and_values():
    runtime = DashboardRuntime()
    app = create_app(runtime=runtime, settings=runtime.settings)
    route = next(
        route for mounted in app.routes
        for route in getattr(getattr(mounted, "original_router", None), "routes", [mounted])
        if getattr(route, "path", None) == "/api/v1/dashboard"
    )
    body = route.endpoint()
    assert set(body) == {"success", "data", "meta"}
    assert set(body["data"]) == {"device", "status", "measurements", "delivery"}
    assert body["data"]["device"]["identity"]["product_name"] == "LCR.iQ"
    assert body["data"]["status"] == {
        "connection_state": "DISCONNECTED", "machine_status": {"return_code": 0},
        "operational_state": None, "data_quality": "GOOD", "stale": False,
    }
    assert body["data"]["measurements"]["gross_quantity"]["value"] == 100.25
    assert body["data"]["delivery"]["delivery_status"]["delivery_code"] == 2
    assert body["data"]["delivery"]["latest_transaction"] is None
    assert body["meta"]["timestamp"].endswith("+07:00")
    assert body["meta"]["warnings"] == []
    assert runtime.published is True
