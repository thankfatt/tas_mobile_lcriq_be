"""Kiểm thử helper và CLI entry points được bổ sung ở Phase 8."""

from __future__ import annotations

import subprocess
import sys
import os
from pathlib import Path

import pytest

from api.config import ApiSettings
from api.cli import main as api_main
from lcp.client import LCPResponse
from lcp.protocol import build_lcp_message, parse_lcp_frame
from lcp_console import format_response, parse_hex_input

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("28", bytes.fromhex("28")),
        ("40 00 04", bytes.fromhex("40 00 04")),
        ("40,00,04", bytes.fromhex("40 00 04")),
        ("400004", bytes.fromhex("40 00 04")),
        ("0x40 0x00 0x04", bytes.fromhex("40 00 04")),
        ("7d", bytes.fromhex("7d")),
    ],
)
def test_console_parse_hex_input(raw: str, expected: bytes) -> None:
    assert parse_hex_input(raw) == expected


@pytest.mark.parametrize("raw", ["", "2", "gg", "0x", "100", "-1", "00 100"])
def test_console_rejects_invalid_hex(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_hex_input(raw)


def test_console_rejects_payload_over_lcp_limit() -> None:
    with pytest.raises(ValueError, match="255 byte"):
        parse_hex_input("00 " * 256)


def test_console_formats_validated_response() -> None:
    raw = build_lcp_message(254, 250, 0x80, bytes((0, 2)) + b"LCR.iQ Sim L\x00")
    response = LCPResponse(parse_lcp_frame(raw))

    output = format_response(response)

    assert "LCP response hợp lệ" in output
    assert "To node       : 254" in output
    assert "From node     : 250" in output
    assert "Return Code   : 0 (0x00)" in output
    assert "LCR.iQ Sim L" not in output  # formatter giữ payload dạng HEX, không tự đoán encoding


def test_api_settings_default_to_localhost(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LCR_HOST", "API_HOST", "LCR_PORT", "API_PORT", "LCR_TO_NODE", "LCR_FROM_NODE"):
        monkeypatch.delenv(name, raising=False)
    settings = ApiSettings.from_env()
    assert settings.device_host == "192.168.1.100"
    assert settings.device_port == 10000
    assert settings.to_node == 250
    assert settings.from_node == 254
    assert settings.api_host == "127.0.0.1"


def test_official_cli_options_reach_central_settings_and_uvicorn(monkeypatch, capsys):
    captured = {}
    monkeypatch.setattr("api.cli.uvicorn.run", lambda app, **kwargs: captured.update(kwargs))
    api_main([
        "--host", "127.0.0.1", "--port", "5001",
        "--lcr-host", "192.168.1.100", "--lcr-port", "10000",
        "--to-node", "250", "--from-node", "254",
    ])
    settings = ApiSettings.from_env()
    assert (captured["host"], captured["port"]) == ("127.0.0.1", 5001)
    assert (settings.device_host, settings.device_port) == ("192.168.1.100", 10000)
    assert (settings.to_node, settings.from_node) == (250, 254)
    assert "Device: 192.168.1.100:10000" in capsys.readouterr().out


def test_cli_device_override_reaches_the_served_app(monkeypatch):
    """Regression: the served app must use --lcr-host, not the import-time default."""
    import api.app  # noqa: F401 - the module-level app already exists, as under `python -m api`

    served = {}
    monkeypatch.setattr("api.cli.uvicorn.run", lambda app, **kwargs: served.update(app=app))
    api_main(["--lcr-host", "127.0.0.1", "--lcr-port", "10001"])
    settings = served["app"].state.settings
    assert (settings.device_host, settings.device_port) == ("127.0.0.1", 10001)
    runtime_settings = served["app"].state.device_runtime.settings
    assert (runtime_settings.device_host, runtime_settings.device_port) == ("127.0.0.1", 10001)


def test_reader_entrypoint_help_is_available() -> None:
    result = subprocess.run(
        [sys.executable, "lcp_reader.py", "--help"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        timeout=10,
        check=False,
    )
    assert result.returncode == 0
    assert "LCR.iQ Integration REST API" in result.stdout
    assert "--lcr-host" in result.stdout


def test_console_entrypoint_help_is_available() -> None:
    result = subprocess.run(
        [sys.executable, "lcp_console.py", "--help"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        timeout=10,
        check=False,
    )
    assert result.returncode == 0
    assert "Console gửi/nhận LCP HEX" in result.stdout
    assert "--from-node" in result.stdout
