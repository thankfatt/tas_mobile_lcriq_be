from __future__ import annotations

import pytest

from api.config import ApiSettings
from api.runtime import DeviceRuntime


def test_device_configuration_defaults_match_official_test_target():
    settings = ApiSettings()
    assert settings.device_host == "192.168.1.100"
    assert settings.device_port == 10000
    assert settings.to_node == 250
    assert settings.from_node == 254
    assert settings.api_host == "127.0.0.1"
    assert settings.connect_timeout == 5.0
    assert settings.read_timeout == 10.0
    assert settings.api_port == 5001


def test_device_access_timeout_must_be_positive():
    with pytest.raises(ValueError, match="timeout phải lớn hơn 0"):
        ApiSettings(device_access_timeout_seconds=0)


def test_runtime_passes_central_device_and_node_settings_to_lcp_client(monkeypatch):
    created = []

    class FakeClient:
        def __init__(self, host, port, **kwargs):
            self.host = host
            self.port = port
            self.kwargs = kwargs
            self.exchange_sequence = 0
            self.is_connected = False
            created.append(self)

        def connect(self):
            self.is_connected = True

        def synchronize(self):
            return None

        def disconnect(self):
            self.is_connected = False

    monkeypatch.setattr("lcp.client.LCPClient", FakeClient)
    settings = ApiSettings(
        device_host="192.168.1.100",
        device_port=10000,
        to_node=250,
        from_node=254,
    )
    runtime = DeviceRuntime(settings)
    with runtime.device_session():
        assert created[0].is_connected
    assert created[0].is_connected is False
    assert (created[0].host, created[0].port) == ("192.168.1.100", 10000)
    assert created[0].kwargs["to_node"] == 250
    assert created[0].kwargs["from_node"] == 254
