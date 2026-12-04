"""Opt-in read-only test against the configured physical LCR.iQ."""

import os

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.config import ApiSettings
from api.runtime import DeviceRuntime


pytestmark = pytest.mark.skipif(
    os.getenv("LCR_REAL_DEVICE_TEST") != "1",
    reason="Set LCR_REAL_DEVICE_TEST=1 and explicitly run this test module.",
)


def test_security_api_on_real_device():
    settings = ApiSettings(
        device_host=os.getenv("LCR_HOST", "192.168.1.100"),
        device_port=int(os.getenv("LCR_PORT", "10000")),
        to_node=int(os.getenv("LCR_TO_NODE", "250")),
        from_node=int(os.getenv("LCR_FROM_NODE", "254")),
        connect_timeout=3.0,
        read_timeout=2.0,
        device_access_timeout_seconds=5.0,
        stale_after_seconds=5.0,
        cors_origins=(),
    )
    app = create_app(runtime=DeviceRuntime(settings), settings=settings)
    with TestClient(app) as http:
        identity = http.get("/api/device/identity", timeout=10)
        assert identity.status_code == 200, identity.text
        assert identity.json()["data"]["product_id"] == 2, "Unexpected device identity; stop test."

        status = http.get("/api/device/status", timeout=10)
        assert status.status_code == 200, status.text
        assert not status.json()["data"]["delivery_active"], "Delivery active; stop read test."

        for _ in range(2):
            response = http.get("/api/v1/device/security", timeout=15)
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["success"] is True, body
            assert body["meta"]["session_closed"] is True
            assert {v["sourceField"] for v in body["data"].values()} == {19, 73, 275}
            assert all(v["status"] == "OK" for v in body["data"].values())
