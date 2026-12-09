# LCR.iQ API Contract (Session Based)

## Data path

Java Backend and Flutter call FastAPI. A route that communicates with the device acquires the process-local device access lock, opens a new TCP/LCP client, synchronizes LCP, performs all reads or the single requested business operation, then closes the client before returning. The runtime does not keep a client, socket, monitoring thread, or reconnect thread.

Run on the development computer with the confirmed configuration:

```powershell
.\.venv\Scripts\python.exe -m api --host 127.0.0.1 --port 5001 --lcr-host 192.168.1.100 --lcr-port 10000 --to-node 250 --from-node 254
```

The CLI writes settings into the process environment once; `ApiSettings` is the central source used to construct each LCP client. The API binds localhost. A different computer cannot use `127.0.0.1` to reach the development host; cross-device access requires an explicit network and authentication design.

## Dashboard endpoint

`GET /api/v1/dashboard` opens one request-scoped LCP session and returns the showcase response groups `device`, `status`, `measurements`, `delivery`, and `meta`. `delivery.latest_transaction` contains the device's last delivery details when available (sale number, product number, start/end time, gross and net quantity). It uses the existing read-only transaction service and is `null` when the device cannot provide those fields. The older `/api/v1/device/snapshot` path remains as a hidden compatibility alias. The standalone `GET /api/delivery/status` route has been removed; delivery status remains in the dashboard response and delivery details API.

Success envelope:

```json
{
  "success": true,
  "data": {
    "device": {"identity": {}, "firmware": {}},
    "status": {"connection_state": "DISCONNECTED", "machine_status": {}, "operational_state": null, "data_quality": "GOOD", "stale": false},
    "measurements": {
      "gross_quantity": {"value": null, "unit": null, "status": "UNKNOWN"},
      "net_quantity": {"value": null, "unit": null, "status": "UNKNOWN"},
      "flow_rate": {"value": null, "unit": null, "status": "UNKNOWN"},
      "temperature": {"value": null, "unit": null, "status": "UNKNOWN"},
      "preset": {"type": null, "value": null, "gross_value": null, "net_value": null, "unit": null, "status": "UNKNOWN"},
      "current_product": {
        "product_number": {"value": null, "rawValue": null, "status": "UNKNOWN"},
        "product_type": {"value": null, "displayValue": null, "rawValue": null, "status": "UNAVAILABLE", "sourceField": 94, "dataType": "LIST", "listNumber": 2}
      }
    },
    "delivery": {"delivery_status": {}, "latest_transaction": null}
  },
  "meta": {
    "timestamp": "ISO-8601 timestamp with timezone",
    "warnings": []
  }
}
```

Unsupported or partial reads are represented with null/known warnings when the service can safely continue. The endpoint does not include raw LCP frame diagnostics by default. Existing unversioned read endpoints remain available and retain their current response fields, including diagnostics, during migration.

## Existing read APIs

Identity/version, individual/extended fields, field parameters, measurements and delivery routes use request-scoped sessions. Standalone security/machine status routes and transaction/ticket routes have been removed. Multiple LCP reads required within a retained route share that session.

## Control APIs

Preset, Start, Stop, and End delivery routes create a request-scoped session and close it after the operation. Transaction acknowledgement is no longer exposed. Delivery control routes are restricted to ADMIN; an unknown command outcome is never retried automatically.

`POST /api/connect` and its legacy GET alias perform one dashboard snapshot read and close it; they do not establish a lasting connection. Disconnect aliases remain as no-op compatibility endpoints. `/api/status`, `/api/data`, and `/api/connection` expose cached state; `connected=false` means no TCP session is currently being held, not that a prior one-shot read necessarily failed.

## Concurrency and limits

The access lock is process-local and has a configured bounded wait (`LCR_DEVICE_ACCESS_TIMEOUT_SECONDS`, default 10 seconds). Run one API worker per physical device unless a cross-process device lock is introduced. Multiple Uvicorn workers or separate API applications do not share this lock. TCP connect and individual LCP reads use their configured timeouts; a composite request duration may be longer than one read timeout because it can contain several LCP exchanges.

## Current endpoint inventory and errors

See [`docs/API_INVENTORY.md`](docs/API_INVENTORY.md) for the original LCP/legacy route inventory, messages/fields, test coverage, and limitations. Phase 9 adds database-backed CRUD routes under `/api/v1/users`, `/drivers`, `/vehicles`, `/devices`, and `/measurements/sessions`. Error responses use `success:false`, `error.code`, and `error.message`; they include additive `meta.data_quality="ERROR"` and `meta.session_closed=true`. Existing success payloads are intentionally not rewritten because legacy clients may depend on their current shape.

## Measurement session capture

Phase 9 sessions keep `capture_status` (`NOT_CAPTURED`, `CAPTURING`, `CAPTURED`, `FAILED`). Each session permits exactly one capture attempt. The API claims it with a conditional database update and commits before opening the request-scoped LCP session. A failed attempt is final. A unique database constraint allows no more than one snapshot per session; the ORM relationship is one-to-one. Completion requires an in-progress session, `CAPTURED`, and its snapshot. Read the snapshot with `GET /api/v1/measurements/sessions/{id}/snapshot`; no snapshot list route is provided.

Sessions also have optional TAS planning fields: `preset` (up to 80 characters), `target_quantity` (nonnegative decimal, up to 6 fractional digits), and `target_quantity_unit` (up to 50 characters). Include them when creating a session, or update them with `PATCH /api/v1/measurements/sessions/{id}`. Updates are allowed only for an in-progress session before capture, and only by ADMIN or the owning OPERATOR. They are database-only values and do not issue LCP preset or control commands. Apply migration `20261207_0002` with `alembic upgrade head`.

### Read endpoint examples

The versioned device APIs return `success`, `data`, and `meta`; `meta.data_quality` may be `GOOD`, `PARTIAL`, `WARNING`, or `UNKNOWN` according to the route, and fields can carry `UNKNOWN`/`UNAVAILABLE`. Legacy endpoints retain their established envelopes and diagnostics.

Transaction oldest read is disabled by default (`LCR_ENABLE_TRANSACTION_RECORD_READ=false`). When enabled it performs one `0x2A` read. RC 125 is not documented by the reviewed reference and remains UNKNOWN; transaction-buffer side effects also remain UNKNOWN. Do not enable until separately verified.
