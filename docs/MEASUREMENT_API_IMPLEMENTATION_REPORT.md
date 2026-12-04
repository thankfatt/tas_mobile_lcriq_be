# Phase 2 Measurement API Implementation Report

## Scope

Added `GET /api/v1/device/measurements` to the existing FastAPI application. The endpoint reuses the existing `DeviceRuntime.device_session()` and `DeviceService.get_field()` methods. A single HTTP request opens one TCP/LCP session, performs read-only `Message 0x20` field reads through that session, then exits the context manager so the runtime closes the connection in `finally`.

No new app/server, polling worker, simulator, or real-device connection was added. The legacy `GET /api/device/measurements`, Device Status API, Security API, Delivery API, and Transaction API were not changed.

Field 39 uses the Revision L List 14 mapping in both measurement paths: raw `0 -> 2` decimal places, `1 -> 1`, and `2 -> 0`. The mapping is shared by `DeviceService` and `MeasurementService`, so the legacy route and the versioned Measurement API use the same interpretation. The legacy `volume_decimals` result is now the resolved number of decimal places rather than the raw List 14 index. An undefined List 14 value is rejected in the legacy service instead of being treated as a decimal exponent.

## Fields returned

| API key | Field / decode | Unit and scaling | Outcome |
|---|---|---|---|
| `gross_count` | Field 44, `VOLUME`, signed 32-bit big-endian | Field 39 decimal-list conversion; Field 38 unit | Implemented |
| `net_count` | Field 45, `VOLUME`, signed 32-bit big-endian | Field 39; Field 38 | Implemented |
| `gross_quantity` | Field 2, `VOLUME`, signed 32-bit big-endian | Field 39; Field 38 | Implemented |
| `net_quantity` | Field 3, `VOLUME`, signed 32-bit big-endian | Field 39; Field 38 | Implemented |
| `gross_totalizer` | Field 17, `VOLUME`, signed 32-bit big-endian | Field 39; Field 38 | Implemented |
| `net_totalizer` | Field 18, `VOLUME`, signed 32-bit big-endian | Field 39; Field 38 | Implemented |
| `flow_rate` | Field 4, `VOLUME`, signed 32-bit big-endian | Field 39; Field 38 per Field 41 | Implemented |
| `prover_quantity` | Field 46, `SFLOAT+3`, signed IEEE-754 32-bit big-endian | Numeric value decoded; unit is UNKNOWN because the reviewed LCP entry does not explicitly identify its unit source | Numeric read implemented; unit unresolved |
| `temperature` | Optional Field 7, `SFLOAT+1`, signed IEEE-754 32-bit big-endian | Unit from Field 35; no Celsius/Fahrenheit conversion | Optional read implemented; device may reject with Return Code 67 |
| `density` | No field read | Field 130 is documented as Average Density, not confirmed as Diagnostics Raw Density | UNKNOWN |
| `raw_density_temperature` | No field read | No confirmed LCP field mapping found | UNKNOWN |

Field 39 is a List 14 index, converted as `0 -> 2`, `1 -> 1`, `2 -> 0` displayed decimal places. The service does not use the enum index itself as the exponent. Unknown indexes leave the scaled value `null` while preserving the raw integer and mark that field UNKNOWN.

## JSON contract

Each mapped field includes `value`, `displayValue`, `sourceField`, `dataType`, `widthBytes`, `unit`, and `status`. Where a field has a numeric raw representation, `rawValue` and `rawHex` are retained. Units and scale metadata identify the source fields. Unmapped values are returned with `value: null`, `sourceField: null`, and `status: UNKNOWN`; they are never replaced with zero.

Example shape (sample numbers are test fixture values, not device data):

```json
{
  "success": true,
  "data": {
    "gross_quantity": {
      "value": "123.45",
      "displayValue": "123.45 litre",
      "sourceField": 2,
      "dataType": "VOLUME",
      "widthBytes": 4,
      "unit": "litre",
      "unitSourceFields": [38],
      "decimalPlaces": 2,
      "decimalPlacesSourceField": 39,
      "rawValue": 12345,
      "rawHex": "00 00 30 39",
      "status": "OK"
    },
    "prover_quantity": {
      "value": 25.125,
      "displayValue": "25.125 (unit UNKNOWN)",
      "sourceField": 46,
      "dataType": "SFLOAT+3",
      "widthBytes": 4,
      "unit": null,
      "unitSourceField": null,
      "displayDecimalPlaces": 3,
      "status": "UNKNOWN"
    },
    "density": {
      "value": null,
      "displayValue": "UNKNOWN",
      "sourceField": null,
      "dataType": null,
      "widthBytes": null,
      "unit": null,
      "status": "UNKNOWN"
    }
  },
  "meta": {
    "timestamp": "<request timestamp>",
    "data_quality": "PARTIAL",
    "warnings": [
      {"field": "prover_quantity", "sourceField": 46, "status": "UNKNOWN", "message": "Field 46 unit source is not specified in the reviewed LCP field definition."},
      {"field": "density", "sourceField": null, "status": "UNKNOWN", "message": "Field 130 is documented as Average Density; equivalence to screen Raw Density is unverified."},
      {"field": "raw_density_temperature", "sourceField": null, "status": "UNKNOWN", "message": "No confirmed LCP field mapping for Raw Density Temperature."}
    ],
    "session_closed": true
  }
}
```

`data_quality` is `PARTIAL` when any requested field is ERROR, UNAVAILABLE, or UNKNOWN. As long as Density and Raw Density Temperature remain unmapped, this endpoint will normally report PARTIAL even when its mapped measurements are decoded successfully.

## Errors and session handling

- A documented Return Code 67 while reading optional Field 7 produces `temperature.status = UNAVAILABLE`, includes Return Code 67, and does not replace other measurements with zero.
- Device-rejected fields and malformed field widths are represented as per-field errors; the endpoint continues reading other independent fields.
- TCP/LCP transport failures propagate to the existing FastAPI exception handling. The request-scoped runtime context still closes the TCP session in its `finally` path.
- The endpoint performs no Set Field, Issue Command, delivery control, Digital Valve Test, reset, output toggle, or transaction acknowledgment.

## Test results

Unit/API tests run using the current `.venv` and mock objects; they do not open an LCR TCP socket:

- Measurement service tests: decode mappings, big-endian VOLUME/SFLOAT values, List 14 scale, units, unknown metadata, malformed width and optional Field 7 rejection.
- Measurement API tests: response envelope, `data_quality`, and session close after success and propagated transport error.
- Phase 1 regressions: Status service/API and Security service tests.
- Original Phase 2 result before the legacy scaling correction: **29 passed**.

Run command:

The Field 39 correction regression run also covered the legacy DeviceService calculation, legacy HTTP route, DeviceRuntime snapshot, versioned MeasurementService, Device Status service/API, and Security service. Result after this correction: **39 passed**.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/services/test_legacy_volume_scaling.py tests/unit/services/test_measurement_service.py tests/unit/test_measurement_api.py tests/unit/services/test_status_service.py tests/unit/test_status_api.py tests/unit/services/test_security_service.py -q
```

There is no separate Security API route test file in the current unit-test suite; the available Security service tests passed. No Security code was changed.

A separate local HTTP smoke test used the existing FastAPI app on `127.0.0.1:5002` with `DeviceRuntime.device_session` replaced by an in-memory mock. `GET /api/v1/device/measurements` returned HTTP 200, `success: true`, `data_quality: PARTIAL`, `session_closed: true`; the mock's Field 7 rejection with Return Code 67 appeared as `temperature.status: UNAVAILABLE`. The temporary process was stopped after the request. This test opened only the local HTTP connection and did not connect to the LCR.iQ.

The measurement implementation has not been verified against an LCR.iQ device. No hardware response or physical UI comparison is claimed.

## Legacy Field 39 scaling correction

The legacy `GET /api/device/measurements` route and `DeviceRuntime.collect_dashboard_snapshot()` call `DeviceService.get_measurements()`. That method previously used the raw Field 39 List 14 index as the exponent in `10 ** index`. It now resolves the documented List 14 entry first and applies `10 ** decimal_places`. `GET /api/v1/device/measurements` uses the same shared mapping helper. No field IDs, route names, or response keys were changed.

Mock-only regression cases cover all three List 14 values in the DeviceService legacy calculation, legacy HTTP route, DeviceRuntime snapshot, and the versioned MeasurementService decoder. The tests do not open a TCP connection or send LCP frames to hardware.
