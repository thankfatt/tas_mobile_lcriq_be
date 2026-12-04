# API Inventory (current OpenAPI)

Generated from the current FastAPI route definitions. Public OpenAPI currently contains 35 paths. Every listed device route except `/health` and cached-state routes uses `DeviceRuntime.device_session()`; session cleanup is in the runtime context manager. Hidden compatibility routes are listed separately. Evidence is CODE_VERIFIED; message/field mappings are DOCUMENTED only where listed below. No route is DEVICE_VERIFIED by this audit.

| Method / path | Purpose / inputs | LCP data/actions | Response / HTTP & tests | Limits |
|---|---|---|---|---|
| GET `/health` | API/runtime health | No LCP | `{success,api,device}`; 200; no dedicated route test noted | Device field is runtime state, not active connectivity |
| GET `/api/status` | Cached snapshot | No new LCP | Runtime state; 200 | Legacy shape; may be stale |
| GET `/api/connection` | Cached connection state | No LCP | Connection/data freshness fields; 200 | one-shot sessions mean usually disconnected |
| POST `/api/connect`, POST `/api/disconnect`, POST `/api/monitor/refresh` | Compatibility/manual snapshot actions | snapshot: 0x00, 0x26, 0x23 (optional), fields/status | runtime status; HTTP errors via handlers | no persistent connection or worker |
| GET `/api/v1/device/snapshot` | One dashboard read | 0x00, 0x26, 0x23, measurement fields, 0x28 | `{success,data,meta}`; response model; mock coverage exists | partial data if optional reads unsupported |
| GET `/api/device/identity`, `/api/device/version`, `/api/device/security-level` | Identity, firmware, security level | 0x00, 0x26, 0x27 | legacy `read_result` envelope; 200/errors through handlers | diagnostics included |
| GET `/api/v1/device/security` | Security fields 19, 73, 275 | 0x20 fields 19/73; 0x40 field 275 | `{success,data,meta}`; service tests | only documented safe fields |
| GET `/api/device/status`, GET `/api/v1/device/status` | Machine/delivery status | 0x23 / 0x28; status decode | legacy raw envelope / versioned `{success,data,meta}`; status tests | some mappings remain UNKNOWN |
| GET `/api/device/values/gross-qty`, `/net-qty`, `/gross-count`, `/net-count`, `/shift-gross`, `/shift-net`, `/gross-total`, `/net-total` | Named one-field reads | 0x20 target plus Field 39 when VOLUME | legacy field result; `read_named_field` path | unit/value unknown if supporting metadata unavailable |
| GET `/api/device/field-parameters` | Discover metadata | 0x7A blocks | legacy top-level envelope | firmware support required |
| GET `/api/device/measurements`, GET `/api/v1/device/measurements` | Legacy/versioned measurements | 0x20 fields (plus Field 39/38/41/35 as applicable) | legacy diagnostic envelope / versioned data+meta; measurement tests | density fields intentionally UNKNOWN |
| GET `/api/v1/device/delivery-details` | Documented Delivery Details fields | 0x20 fields 0,2,3,5,6,13,14,15,17,18,27; Field 39 | data+meta; delivery-detail tests | Product Name, Weight Preset, Aux Outputs, Price, Shift Start excluded |
| GET `/api/v1/device/dashboard` | Flutter dashboard in one device session | Measurements/status/delivery details plus last-delivery Fields 0,1,7,11,17,22,35,38,39,89,90,100,126,128,129,262 | `{success,data,meta}`; dashboard/service tests | Product Name UNKNOWN; Field 128 time base unresolved; Field 17 is not confirmed as last-delivery end reading |
| GET `/api/delivery/status` | Delivery state | 0x28 | legacy `read_result` | read-only |
| POST `/api/delivery/preset`, `/api/delivery/start`, `/api/delivery/stop`, `/api/delivery/pause`, `/api/delivery/end` | Device control | write/issue command | Start/stop/pause/end require UUID `command_id`; request validation 422, domain errors 409/422 | Start/stop/pause/end are persisted and deduplicated for 24 hours; an unresolved command ID is never resent |
| GET `/api/transactions` | Oldest + last delivery summary | 0x28, 0x2A, fields/0x40 as service requires | legacy top-level response | not a paginated history; `?delete=true` rejected 405 |
| GET `/api/v1/transactions/oldest` | Gated oldest record read | one 0x2A when enabled | data+meta; 503 while disabled; transaction tests | feature defaults false; RC125 UNKNOWN; buffer effect UNKNOWN |
| POST `/api/transactions/acknowledge` | Destructive transaction removal | 0x2A then 0x2B | confirmation/sale-number validation; 400/409 | destructive; excluded from safe read workflows |
| GET `/api/transactions/last-delivery` | Last delivery detail | fields via 0x20/0x40 | legacy `read_result` | mapping details documented in service |
| GET `/api/ticket?max_lines=100` | Last ticket text, max_lines 1..500 | 0x2C then 0x2D | lines/text/truncated | ticket text is not transaction history or Audit Trail |

Hidden compatibility paths: GET `/api/data`, GET `/api/connect`, GET `/api/disconnect`, GET `/api/device/values/{field_key}`, GET `/api/device/fields/{field_number}`, POST `/api/start`, `/api/stop`, `/api/end`. Do not remove without client compatibility evidence.

Errors: 422 validation/device rejection; 503 connection/device access; 504 LCP timeout; 502 invalid device response; 409 busy/pending/precondition/unknown outcome; 500 generic server error. Error bodies now include additive `meta.data_quality=ERROR` and `meta.session_closed=true`; details may carry protocol diagnostics for device command rejection.

No authentication/authorization exists. Default bind is localhost. Do not expose control APIs to an untrusted network; deployment auth/reverse-proxy policy remains a production blocker.
