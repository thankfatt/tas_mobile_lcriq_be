# API Response Standard

## Versioned dashboard response

`GET /api/v1/device/snapshot` is the new frontend contract. It returns `success`, `data`, and `meta`. Data fields carry decoded display values and Vietnamese labels where the project has a confirmed interpretation. Machine and delivery status retain a `raw` object alongside a `decoded` view. Unknown values remain raw and are not guessed.

`meta.timestamp` is ISO-8601 with UTC offset. `meta.data_quality` is `GOOD` when no read warning occurred and `PARTIAL` when an optional/supported read is unavailable or a measurement warning is present. `meta.warnings` contains the reason when known.

The dashboard endpoint omits raw request/response frames, CRC diagnostics, and legacy `session_closed` flags from its business payload. Existing endpoints keep their established response shapes while clients migrate; do not remove or rename their fields in this stage.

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
2. Point Java/Flutter dashboard reads to `/api/v1/device/snapshot` and update them against this envelope.
3. Migrate individual detail screens to the existing one-shot read routes.
4. Compare client usage and remove legacy aliases only in a separately approved compatibility change.
