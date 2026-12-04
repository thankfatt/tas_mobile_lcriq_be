# API Inventory (current OpenAPI)

This inventory documents retained LCP routes. Transaction/ticket routes and standalone security/machine status routes have been removed. CRUD and Measurement Session APIs are documented in the Phase 9 section of `README.md`.

| Method / path | Purpose / inputs | LCP data/actions | Response / HTTP & tests | Limits |
|---|---|---|---|---|
| GET `/health` | API/runtime health | No LCP | `{success,api,device}`; 200; no dedicated route test noted | Device field is runtime state, not active connectivity |
| GET `/api/status` | Cached snapshot | No new LCP | Runtime state; 200 | Legacy shape; may be stale |
| GET `/api/connection` | Cached connection state | No LCP | Connection/data freshness fields; 200 | one-shot sessions mean usually disconnected |
| POST `/api/connect`, POST `/api/disconnect`, POST `/api/monitor/refresh` | Compatibility/manual snapshot actions | snapshot: 0x00, 0x26, 0x23 (optional), fields/status | runtime status; HTTP errors via handlers | no persistent connection or worker |
| GET `/api/v1/dashboard` | One dashboard showcase read | 0x00, 0x26, 0x23 (optional), measurement fields, 0x28 | `{success,data,meta}`; grouped device/status/measurements/delivery | measurement units remain null when not returned by the current service |
| GET `/api/device/identity`, `/api/device/version` | Identity and firmware | 0x00, 0x26 | legacy `read_result` envelope; diagnostics included | read-only |
| GET `/api/device/values/gross-qty`, `/net-qty`, `/gross-count`, `/net-count`, `/shift-gross`, `/shift-net`, `/gross-total`, `/net-total` | Named one-field reads | 0x20 target plus Field 39 when VOLUME | legacy field result; `read_named_field` path | unit/value unknown if supporting metadata unavailable |
| GET `/api/device/field-parameters` | Discover metadata | 0x7A blocks | legacy top-level envelope | firmware support required |
| GET `/api/device/measurements`, GET `/api/v1/device/measurements` | Legacy/versioned measurements | 0x20 fields (plus Field 39/38/41/35 as applicable) | legacy diagnostic envelope / versioned data+meta; measurement tests | density fields intentionally UNKNOWN |
| GET `/api/v1/device/delivery-details` | Documented Delivery Details fields | 0x20 fields 0,2,3,5,6,13,14,15,17,18,27; Field 39 | data+meta; delivery-detail tests | Product Name, Weight Preset, Aux Outputs, Price, Shift Start excluded |
| POST `/api/delivery/preset`, `/api/delivery/start`, `/api/delivery/stop`, `/api/delivery/end` | Device control | write/issue command | command result; request validation 422, domain errors 409/422 | state-changing; never call during read-only testing |

Hidden compatibility paths: GET `/api/data`, GET `/api/connect`, GET `/api/disconnect`, GET `/api/device/values/{field_key}`, GET `/api/device/fields/{field_number}`, POST `/api/start`, `/api/stop`, `/api/end`. Do not remove without client compatibility evidence.

Errors: 422 validation/device rejection; 503 connection/device access; 504 LCP timeout; 502 invalid device response; 409 busy/pending/precondition/unknown outcome; 500 generic server error. Error bodies now include additive `meta.data_quality=ERROR` and `meta.session_closed=true`; details may carry protocol diagnostics for device command rejection.

Swagger and `/health` are public; other retained API routes require a JWT Bearer token. ADMIN may manage master records and issue delivery control commands. OPERATOR may read master data and operate only their own measurement sessions. The API still binds to localhost by default.
