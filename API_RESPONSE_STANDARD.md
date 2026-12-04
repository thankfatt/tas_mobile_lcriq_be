# API Response Standard

## Versioned dashboard response

`GET /api/v1/dashboard` is the dashboard showcase contract. It returns `success`, `data`, and `meta`; `data` contains `device.identity`, `device.firmware`, `status`, `measurements`, and `delivery.delivery_status`. Each measurement has `value`, `unit`, and `status`; unit is null when the source service does not provide it. Unknown values remain explicit and are not guessed.

`meta.timestamp` is ISO-8601 with the Vietnam UTC+07:00 offset. `status.data_quality` is `GOOD` when no read warning occurred and `PARTIAL` when an optional/supported read is unavailable or a measurement warning is present. `meta.warnings` contains the reason when known.

The dashboard endpoint omits raw request/response frames, CRC diagnostics, and legacy `session_closed` flags. `/api/v1/device/snapshot` remains as a hidden compatibility alias.

## Errors

Errors use the existing envelope:

```json
{
  "success": false,
  "error": {
    "code": "DEVICE_TIMEOUT",
    "message": "..."
  }
}
```

The device access lock timeout returns `DEVICE_ACCESS_TIMEOUT` with HTTP 503. Transport connection failures use `DEVICE_CONNECTION_ERROR`; LCP response timeout uses `DEVICE_TIMEOUT`; device command rejection remains `DEVICE_COMMAND_REJECTED`. A control command with uncertain outcome must not be retried automatically.

## Migration

1. Keep current unversioned response shapes for existing frontend code.
2. Point Java/Flutter dashboard reads to `/api/v1/dashboard` and bind to its grouped envelope.
3. Use the retained CRUD, measurement-session, measurement, and delivery-details APIs for other workflows.
