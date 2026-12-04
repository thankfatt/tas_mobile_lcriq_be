# API Field Mapping

The authoritative screen-to-field table and its evidence notes remain in [`docs/SCREEN_FIELD_MAPPING.md`](docs/SCREEN_FIELD_MAPPING.md). This file records how that data is exposed by the session-based API:

| API data | LCP source used by project | API exposure | Evidence note |
|---|---|---|---|
| Product identity | Product Identity message `0x00` | Snapshot `data.identity`; detail route `/api/device/identity` | Product name/id returned by device |
| Firmware | Version message `0x26` | Snapshot `data.firmware`; detail route `/api/device/version` | Major/minor values from response |
| Machine status | Message `0x23` | Snapshot `data.machine_status` | Optional; unknown/unavailable status must remain explicit |
| Delivery status | Message `0x28` | Snapshot `data.delivery_status`; detail route `/api/delivery/status` | One read within snapshot; decoded bit labels only where documented |
| Flow/Gross/Net/Temperature | Device fields read by `DeviceService.get_measurements()` | Snapshot `data.measurements`; detail route `/api/device/measurements` | Temperature may be partial if Field 7 is rejected |
| Individual fields | Get Field `0x20` or Get Extended Field `0x40` | `/api/device/fields/{field_number}` and named field routes | Unconfirmed types stay raw/UNKNOWN |
| Field metadata | Message `0x7A` | `/api/device/field-parameters` | Firmware support and metadata termination need device confirmation |
| Transactions and ticket | Read messages implemented in `TransactionService` | `/api/transactions`, `/api/transactions/last-delivery`, `/api/ticket` | Read routes do not acknowledge/delete |

All listed device routes use one TCP/LCP session per HTTP request. A route that needs multiple fields performs those reads within the same session. The table does not claim every item is supported on all models/firmware; see `docs/SCREEN_FIELD_MAPPING.md` for mapping confidence.
