# Security API Phase 1 Implementation Report

## Files changed

- `api/app.py` — added `GET /api/v1/device/security`.
- `services/security_service.py` — added decoder and read-only orchestration for fields 19, 73, 275.
- `tests/unit/services/test_security_service.py` — decoder/service tests.
- `tests/api/test_security_route.py` — API contract test using the project test fixture.

## Endpoint and JSON contract

Each successful field contains `value` (raw numeric enum value), `displayValue` (documented label), `sourceField`, and `status`. If a field is rejected by LCP or has malformed width, it has null values and `status: ERROR`, with an error message. The overall response is partial (`success: false`, `data_quality: PARTIAL`) if any field failed. The endpoint omits raw diagnostics. It opens one request-scoped session and returns after the context manager has disconnected.

Example shape (values below illustrate the schema only; not a device reading):

```json
{
  "success": true,
  "data": {
    "date_format": {"value": 1, "displayValue": "DD/MM/YY", "sourceField": 19, "status": "OK"},
    "user_security": {"value": 1, "displayValue": "UNLOCKED", "sourceField": 73, "status": "OK"},
    "menu_access_protection": {"value": 0, "displayValue": "NONE", "sourceField": 275, "status": "OK"}
  },
  "meta": {"timestamp": "ISO-8601", "session_closed": true, "data_quality": "GOOD"}
}
```

## Protocol mapping

- Field 19 and 73: Get Field Data `0x20`, request message bytes `20 13` / `20 49` (field IDs shown in hex); response data follows `rc`, `devStatus` (LCP Revision L, p. 16).
- Field 275: Get Extended Field Data `0x40`, request message bytes `40 01 13` (16-bit unsigned field number, big-endian); response data follows `rc`, `devStatus` (LCP Revision L, p. 21).
- Enum decoding: LCP Revision L pp. 41, 43, 55.

## Real-device-first migration update

- Removed `simulator/`.
- Removed simulator-backed `tests/api/`, `tests/integration/`, and `tests/system/`; tests in these suites required FakeLCR TCP sessions and were not retained as device-touching unit tests.
- `pyproject.toml` now limits default pytest discovery to `tests/unit`; `tests/real_device/` requires an explicit path and `LCR_REAL_DEVICE_TEST=1`.
- Updated README, CLI help, console help, `.env.example`, and the device service comment to remove active simulator instructions.
- Added `REAL_DEVICE_TEST_GUIDE.md` and opt-in `tests/real_device/test_real_device_security.py`.
- Added a manual-refresh HTML page at `/` inside the existing FastAPI app; it calls `/health` and the existing `GET /api/v1/device/security` endpoint and displays target plus fields 19/73/275.

## Test result

- Service unit tests: **15 passed**.
- All unit tests: **incomplete**; run emitted 15 passing cases then stalled at `tests/unit/test_client.py::test_client_synchronizes_then_sends_command_with_toggled_identifier`; interrupted. This suite still includes socket-level client tests and needs conversion to non-network mocks for the stated unit-test policy.
- FastAPI import/initialization: **PASS** (`LCR.iQ Integration API` imports). Route path check by direct route equality did not match because routes may be mounted/wrapped; no endpoint HTTP test was completed.
- TCP preflight to `192.168.1.100:10000`: **FAIL** (`TcpTestSucceeded=False`; no interface/source address reported in the environment).
- Physical Security API: **NOT RUN** because preflight failed. No hardware success is claimed.

## Not implemented

Fields 20, 42/50, 80, 82, 99, 72, 74, 81, Maintenance Key and Factory Key are not in the response. Audit Trail is out of scope. No device writes, control commands, polling, or persistent sessions were added.

## Hardware follow-up

On the target device, verify that fields 19/73/275 return one-byte values and compare the labels against the Security screen. Confirm firmware support for extended field 275. No hardware compatibility is claimed by this report.
