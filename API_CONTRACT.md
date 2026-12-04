# LCR.iQ API Contract (Session Based)

## Data path

Java Backend and Flutter call FastAPI. A route that communicates with the device acquires the process-local device access lock, opens a new TCP/LCP client, synchronizes LCP, performs all reads or the single requested business operation, then closes the client before returning. The runtime does not keep a client, socket, monitoring thread, or reconnect thread.

Run on the development computer with the confirmed configuration:

```powershell
.\.venv\Scripts\python.exe -m api --host 127.0.0.1 --port 5001 --lcr-host 192.168.1.100 --lcr-port 10000 --to-node 250 --from-node 254
```

The CLI writes settings into the process environment once; `ApiSettings` is the central source used to construct each LCP client. The API binds localhost. A different computer cannot use `127.0.0.1` to reach the development host; cross-device access requires an explicit network and authentication design.

## Dashboard endpoint

`GET /api/v1/device/snapshot` opens one session and reads Device Identity, Firmware Version, Machine Status if supported, Measurements, and Delivery Status. Delivery Status is taken from the measurements read so it is not requested twice. The session closes before the response is returned.

Success envelope:

```json
{
  "success": true,
  "data": {
    "identity": {},
    "firmware": {},
    "machine_status": {"raw": {}, "decoded": {}},
    "measurements": {},
    "delivery_status": {"raw": {}, "decoded": {}}
  },
  "meta": {
    "timestamp": "ISO-8601 timestamp with timezone",
    "data_quality": "GOOD or PARTIAL",
    "warnings": []
  }
}
```

Unsupported or partial reads are represented with null/known warnings when the service can safely continue. The endpoint does not include raw LCP frame diagnostics by default. Existing unversioned read endpoints remain available and retain their current response fields, including diagnostics, during migration.

## Existing read APIs

Identity, version, security level, machine status, individual/extended fields, field parameters, measurements, delivery status, transactions, last delivery, and ticket routes each use one request-scoped session. Multiple LCP reads required within a route share that session.

## Database-backed logs

The backend creates `system_logs` and `device_logs` in the SQLite database
configured by `LCR_LOG_DATABASE_PATH` (default: `lcr_logs.sqlite3` in the
backend directory). The mobile dashboard reads documented Field 80 to identify
the connected device and returns its serial as `data.device_id`.

- `system_logs` stores API request method, path, HTTP status, and severity.
- `device_logs` stores device API request method/path and HTTP outcome.
- Both tables include `device_id`; log reads require an exact serial match:
  `GET /api/v1/logs/system?device_id=<serial>` and
  `GET /api/v1/logs/device?device_id=<serial>`.
- Log routes accept `limit` (1..500) and `offset` for bounded paging.

These are API/backend activity logs, not the LCR.iQ Security screen's Audit
Trail. The reviewed LCP protocol does not document retrieval of those audit
records; do not interpret these tables as a copy of the device's internal
Audit Trail.

## Idempotent delivery commands

`POST /api/delivery/start`, `/api/delivery/stop`, `/api/delivery/pause`, and
`/api/delivery/end` require a UUID `command_id` in the JSON body. `/stop` and
`/pause` represent the existing Pause operation and share the same idempotency
scope. The backend persists the first request before opening a device session,
then returns the saved result for a duplicate ID and matching payload. Reusing
an ID with another device, operation, or payload returns `409`.

Command IDs are retained for 24 hours in the backend SQLite database. An ID
left in `PENDING` after a backend crash is treated as outcome-unknown; the
backend will not send that physical command again. The app retains the ID
locally after a timeout and uses it if the operator repeats the same action.
After a response or reconnect, the app reads the dashboard again to synchronize
actual device state. Since LCR.iQ does not accept idempotency keys over LCP,
this provides at-most-once dispatch per ID; it cannot prove the device did or
did not execute a command if power/connection is lost during the exchange.

An internal `command_idempotency` table stores this 24-hour state separately
from the two user-facing log tables.

## Control APIs

Preset, Start, Stop/Pause, End, and transaction acknowledge routes now create a request-scoped session and close it after the operation. They remain available for compatibility, but must not be called against the physical device during read-only validation. An unknown command outcome is returned as unknown and is never retried automatically.

`POST /api/connect` and its legacy GET alias perform one dashboard snapshot read and close it; they do not establish a lasting connection. Disconnect aliases remain as no-op compatibility endpoints. `/api/status`, `/api/data`, and `/api/connection` expose cached state; `connected=false` means no TCP session is currently being held, not that a prior one-shot read necessarily failed.

## Concurrency and limits

The access lock is process-local and has a configured bounded wait (`LCR_DEVICE_ACCESS_TIMEOUT_SECONDS`, default 10 seconds). Run one API worker per physical device unless a cross-process device lock is introduced. Multiple Uvicorn workers or separate API applications do not share this lock. TCP connect and individual LCP reads use their configured timeouts; a composite request duration may be longer than one read timeout because it can contain several LCP exchanges.

## Current endpoint inventory and errors

See [`docs/API_INVENTORY.md`](docs/API_INVENTORY.md) for the current 35-path OpenAPI inventory, legacy aliases, LCP messages/fields, test coverage, and limitations. Error responses use `success:false`, `error.code`, and `error.message`; they now include additive `meta.data_quality="ERROR"` and `meta.session_closed=true`. Existing success payloads are intentionally not rewritten because legacy clients may depend on their current shape.

### Read endpoint examples

The versioned device APIs return `success`, `data`, and `meta`; `meta.data_quality` may be `GOOD`, `PARTIAL`, `WARNING`, or `UNKNOWN` according to the route, and fields can carry `UNKNOWN`/`UNAVAILABLE`. Legacy endpoints retain their established envelopes and diagnostics.

Transaction oldest read is disabled by default (`LCR_ENABLE_TRANSACTION_RECORD_READ=false`). When enabled it performs one `0x2A` read. RC 125 is not documented by the reviewed reference and remains UNKNOWN; transaction-buffer side effects also remain UNKNOWN. Do not enable until separately verified.
