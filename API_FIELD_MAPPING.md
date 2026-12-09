# API Field Mapping

The authoritative screen-to-field table and its evidence notes remain in [`docs/SCREEN_FIELD_MAPPING.md`](docs/SCREEN_FIELD_MAPPING.md). This file records how that data is exposed by the session-based API:

| API data | LCP source used by project | API exposure | Evidence note |
|---|---|---|---|
| Product identity | Product Identity message `0x00` | Dashboard `data.device.identity`; detail route `/api/device/identity` | Product name/id returned by device |
| Firmware | Version message `0x26` | Dashboard `data.device.firmware`; detail route `/api/device/version` | Major/minor values from response |
| Machine status | Message `0x23` | Dashboard `data.status.machine_status` | Optional; unknown/unavailable status must remain explicit |
| Delivery status | Message `0x28` | Dashboard `data.delivery.delivery_status`; delivery details route `/api/v1/device/delivery-details` | Standalone `/api/delivery/status` route was removed |
| Current Product Type | Get Field Data `0x20`, Field `94` `ProductType_WM`, `LIST+2` | Dashboard `data.measurements.current_product.product_type`; `/api/v1/device/delivery-details` | LCP Revision L List 2 on printed p. 41; Product Number Field 0 is a separate value and is not used to infer type |
| Flow/Gross/Net/Temperature | Device fields read by `DeviceService.get_measurements()` | Dashboard `data.measurements`; detail route `/api/v1/device/measurements` | Unit remains null when not returned by source service |
| Individual fields | Get Field `0x20` or Get Extended Field `0x40` | `/api/device/fields/{field_number}` and named field routes | Unconfirmed types stay raw/UNKNOWN |
| Field metadata | Message `0x7A` | `/api/device/field-parameters` | Firmware support and metadata termination need device confirmation |

Dashboard device reads use one TCP/LCP session per HTTP request. The table does not claim every item is supported on all models/firmware; see `docs/SCREEN_FIELD_MAPPING.md` for mapping confidence.
