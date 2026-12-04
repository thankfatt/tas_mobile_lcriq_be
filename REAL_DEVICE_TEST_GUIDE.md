# Real Device Test Guide

This project no longer includes or launches an LCR.iQ simulator. Unit tests are isolated and do not open TCP sockets. Physical-device tests are opt-in and explicitly target the configured LCR.iQ.

## 1. Verify the network target

In PowerShell, before starting the API:

```powershell
Test-NetConnection 192.168.1.100 -Port 10000 -InformationLevel Detailed
```

Confirm `RemoteAddress` is `192.168.1.100`, `RemotePort` is `10000`, and `TcpTestSucceeded` is `True`. If the connection fails or the interface/source address is missing, stop; do not run the device test. The test then reads product identity (expects LCR.iQ product ID 2) before checking machine state and Security fields.

## 2. Start FastAPI

```powershell
.\.venv\Scripts\python.exe -m api --host 127.0.0.1 --port 5001 --lcr-host 192.168.1.100 --lcr-port 10000 --to-node 250 --from-node 254
```

The API binds only to localhost. In a browser open `http://127.0.0.1:5001/docs`.

## 3. Read the Security API

Call only `GET /api/v1/device/security`. It reads Field 19 and Field 73 using `0x20`, and Field 275 using `0x40`. Each request uses one TCP session and closes it before returning. No raw diagnostics are included by default.

Example response shape (illustrative schema only, not a reading):

```json
{
  "success": true,
  "data": {
    "date_format": {"value": 1, "displayValue": "DD/MM/YY", "sourceField": 19, "status": "OK"},
    "user_security": {"value": 1, "displayValue": "UNLOCKED", "sourceField": 73, "status": "OK"},
    "menu_access_protection": {"value": 0, "displayValue": "NONE", "sourceField": 275, "status": "OK"}
  },
  "meta": {"session_closed": true, "data_quality": "GOOD", "timestamp": "ISO-8601"}
}
```

`session_closed: true` is the API lifecycle indication. The real-device test issues the endpoint twice; both responses must succeed, demonstrating a new request can open a subsequent session. It also checks the identity first and stops if the machine status reports an active delivery.

## 4. Run tests

Unit tests only; they use mocks/fake objects and make no TCP connection:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Real-device test (only after the TCP preflight is successful and the equipment is safe for read testing):

```powershell
$env:LCR_REAL_DEVICE_TEST="1"
.\.venv\Scripts\python.exe -m pytest tests/real_device/test_real_device_security.py -q
Remove-Item Env:LCR_REAL_DEVICE_TEST
```

Optional environment overrides are `LCR_HOST`, `LCR_PORT`, `LCR_TO_NODE`, `LCR_FROM_NODE`; defaults are the explicitly configured `192.168.1.100:10000`, nodes `250/254`. Do not change them unless the operator confirms new values.

## 5. Do not use in read-only testing

Do not call `0x21`, `0x41`, delivery Start/Stop/End/Preset, transaction acknowledge/delete, Reset Register Fields, or any command that changes configuration or device state. Do not call Delivery/Transaction write endpoints or send arbitrary console payloads. If TCP preflight, device identity, inactive-state check, LCP response, or decoding fails, stop and retain the returned error for review.
