# Device Status API — Phase 1 Report

## Files changed

- `api/app.py`: added `GET /api/v1/device/status`; existing `/api/device/status` remains unchanged.
- `services/status_service.py`: decodes documented machine/delivery state and error/event bits.
- `tests/unit/services/test_status_service.py`: mocked decoder/service tests; opens no TCP socket.
- `docs/DEVICE_STATUS_FIELD_MAPPING.md`: source/page-backed mapping and limitations.
- `README.md`: documents the new read-only endpoint.

## Response

```json
{
  "success": true,
  "data": {
    "machine_state": {"value": "IDLE_END_DELIVERY_STATE", "status": "OK"},
    "delivery_state": {"value": "IDLE", "delivery_active": false, "flow_active": false, "status": "OK"},
    "register_state_flags": {"delivery_starting": false, "delivery_active": false, "flow_active": false, "delivery_queued": false, "configuration_event": false, "calibration_event": false},
    "error_flags": {"pulser_error": false, "temperature_error": false, "power_fail_error": false},
    "wm_mode_active": {"value": null, "status": "UNKNOWN"}
  },
  "meta": {"timestamp": "ISO-8601", "session_closed": true, "data_quality": "PARTIAL"}
}
```

Example illustrates the response shape only; it is not a device reading. Actual response includes the documented raw status words and individually decoded documented error flags.

## Verification

- Focused status/model/coordinator unit tests: **6 passed**.
- FastAPI OpenAPI check: **PASS**, `/api/v1/device/status` is registered.
- `compileall api services tests`: **PASS**.
- Device connection was not attempted by this implementation. No real-device verification is claimed.

## Unsupported/unknown

W&M Mode Active and unmapped Diagnostics flags remain null/UNKNOWN or omitted, according to the field map. No Delivery control, transaction, I/O, Digital Valve Test, or Audit Trail operation was added.
