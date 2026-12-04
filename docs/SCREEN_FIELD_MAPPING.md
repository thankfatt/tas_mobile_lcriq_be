# LCR.iQ Physical Screen-to-Field Mapping

**Revision:** Phase 8.1 – mapping baseline  
**Protocol source:** *LCP API Internal Messages for LCP*, Revision L (provided project PDF).  
**Hardware verification:** Not performed in this work. The physical screen labels below come from the screen inventory supplied during the project; exact firmware page layouts, labels, units and field bindings still require confirmation on the target unit.

## 1. Rules and evidence levels

- `DOCUMENTED` means the LCP manual explicitly documents the message/field semantics. It does **not** mean the field has been confirmed on the user's device.
- `UNVERIFIED` means a plausible candidate exists, but the physical screen-to-field relationship, device model/firmware support, units or display formatting has not been demonstrated.
- `NOT DOCUMENTED` means the supplied manual does not establish a safe mapping for that screen.
- `NOT SUPPORTED` means the current software deliberately does not implement the screen/action.
- Read-only first. No Set Field Data (`0x21`), Extended Set Field (`0x41`), Issue Command (`0x24`), Activate Pump & Print (`0x29`), Delete Transaction (`0x2B`), calibration, I/O writes or security changes are exposed by this mapping.
- Field number alone is insufficient: type, width and security metadata should be discovered from `0x7A` on supported LCR.iQ firmware. Do not assume a fixed field count or block size.

## 2. LCP command reference used by this map

| Command | Purpose | Request payload after message ID | Response payload | Access |
|---|---|---|---|---|
| `0x20` | Get Field Data | `fieldNum: UBYTE` | `rc: UBYTE`, `devStatus: UBYTE`, `fieldData: variable` | Read-only |
| `0x23` | Get Machine Status | none | `rc`, `devStatus`, `prnStatus` (bytes), `delStatus` and `delCode` (2-byte words) | Read-only |
| `0x26` | Get Version Number | none | Version response; project parser expects 4 bytes | Read-only |
| `0x28` | Get Delivery Status | none | `rc`, `devStatus`, `delStatus` (2 bytes), `delCode` (2 bytes) | Read-only |
| `0x2A` | Get Transaction Record | model-specific request | model-specific record | Read-only; support must be confirmed |
| `0x2C` / `0x2D` | Get first/next ticket line | transaction/ticket context | ticket line data | Read-only; support must be confirmed |
| `0x40` | Get Extended Field Data | 16-bit field number | `rc`, `devStatus`, variable field data | Read-only |
| `0x7A` | Get LCR.iQ Field Parameters | `param: UBYTE`, `block: UBYTE` | `rc`, `devStatus`, variable metadata bytes | Read-only; LCR.iQ family |

For `0x7A`, parameter `0` returns field types, `1` field widths and `2` edit security levels. Start block at `0` and increment block numbers; device firmware determines block sizes. The manual says to continue until the metadata count equals the device field count, but does not provide a universal fixed field count. The Phase 8.1 discovery service therefore reads sequential blocks until an empty data block, applies a 256-block safety guard and rejects mismatched metadata lengths. Confirm this termination behavior with the target firmware before relying on it in production.

## 3. Screen-to-field mapping

The screen inventory does not include photographs of every page/value. Accordingly, rows without explicit LCP evidence remain unverified rather than guessed.

| Screen | Field Name | LCP Command | Field Number | Data Type | Width | Read/Write | Python Module | API Property | Verification Status |
|---|---|---:|---:|---|---|---|---|---|---|
| Transaction – Select transaction | Sale number / transaction selector | `0x20` candidate | `22` candidate (`SaleNumber`) | Per dynamic metadata | Per dynamic metadata | Read-only mapping only | `services.transaction_service` | `/api/transactions` | UNVERIFIED – selector behavior and exact field binding not confirmed |
| Transaction – Delivery Detail (4 screens) | Gross quantity | `0x20` | `2` (`GrossQty_NE`) | VOLUME | Dynamic via `0x7A`; manual identifies VOLUME | Read-only | `services.device_service` | `data.gross_volume` from `/api/device/measurements` | DOCUMENTED field; physical screen binding UNVERIFIED |
| Transaction – Delivery Detail (4 screens) | Net quantity | `0x20` | `3` (`NetQty_NE`) | VOLUME | Dynamic via `0x7A`; manual identifies VOLUME | Read-only | `services.device_service` | `data.net_volume` from `/api/device/measurements` | DOCUMENTED field; physical screen binding UNVERIFIED |
| Transaction – Delivery Detail (4 screens) | Flow rate | `0x20` | `4` (`FlowRate_NE`) | VOLUME | Dynamic via `0x7A`; manual identifies VOLUME | Read-only | `services.device_service` | `data.flow_rate` from `/api/device/measurements` | DOCUMENTED field; physical screen binding UNVERIFIED |
| Transaction – Delivery Detail (4 screens) | Product temperature | `0x20` | `7` (`Temp_NE`) | SFLOAT+1 | Dynamic via `0x7A`; manual field type `SFLOAT+1` | Read-only | `services.device_service` | `data.temperature` from `/api/device/measurements` | DOCUMENTED field; physical screen binding UNVERIFIED |
| Transaction – Delivery Detail (4 screens) | Sale number | `0x20` candidate | `22` (`SaleNumber`) | Dynamic via `0x7A` | Dynamic via `0x7A` | Read-only | `services.transaction_service` | `/api/transactions` | UNVERIFIED – field width/type and screen binding require device metadata |
| Transaction – Endshift Screen | Shift gross quantity | `0x20` candidate | `13` (`ShiftGross_NE`) | Per dynamic metadata | Per dynamic metadata | Read-only mapping only | `services.device_service` (to be extended) | NOT IMPLEMENTED | UNVERIFIED – screen content/units not captured |
| Transaction – Endshift Screen | Shift net quantity | `0x20` candidate | `14` (`ShiftNet_NE`) | Per dynamic metadata | Per dynamic metadata | Read-only mapping only | `services.device_service` (to be extended) | NOT IMPLEMENTED | UNVERIFIED – screen content/units not captured |
| Transaction – Endshift Screen | Shift delivery count | `0x20` candidate | `15` (`ShiftDeliveries_NE`) | Per dynamic metadata | Per dynamic metadata | Read-only mapping only | `services.device_service` (to be extended) | NOT IMPLEMENTED | UNVERIFIED – screen content/units not captured |
| Wireless Connectivity | Wireless state / network configuration | NOT ESTABLISHED | — | — | — | NOT SUPPORTED | — | NOT IMPLEMENTED | NOT DOCUMENTED – no confirmed LCP field binding in supplied evidence |
| Diagnostics (7 screens) | Device status byte | `0x23` / `0x28` | — | UBYTE | 1 byte | Read-only | `services.device_service` | `/api/device/status`, `/api/delivery/status` | DOCUMENTED command; exact diagnostic screen mapping UNVERIFIED |
| Diagnostics (7 screens) | Delivery status word | `0x23` / `0x28` | — | US (unsigned word) | 2 bytes | Read-only | `services.device_service` | `/api/device/status`, `/api/delivery/status` | DOCUMENTED command; screen labels/bit presentation UNVERIFIED |
| Diagnostics (7 screens) | Delivery code word | `0x23` / `0x28` | — | US (unsigned word) | 2 bytes | Read-only | `services.device_service` | `/api/device/status`, `/api/delivery/status` | DOCUMENTED command; screen labels/bit presentation UNVERIFIED |
| Diagnostics (7 screens) | Printer status | `0x23` | — | UBYTE | 1 byte | Read-only | `services.device_service` | `/api/device/status` | DOCUMENTED command; physical screen binding UNVERIFIED |
| Setup – Register (5 screens) | Register configuration fields | `0x20` candidates only after field identification | NOT ESTABLISHED | Dynamic via `0x7A` | Dynamic via `0x7A` | Read-only mapping only | `services.device_service` | NOT IMPLEMENTED | UNVERIFIED – individual labels/field numbers not supplied |
| Setup – Meter (4 screens) | Meter configuration/calibration values | NOT ESTABLISHED | NOT ESTABLISHED | — | — | NOT SUPPORTED | — | NOT IMPLEMENTED | NOT DOCUMENTED – do not infer write mapping |
| Setup – Calibration (4 screens) | Calibration parameters | NOT ESTABLISHED | NOT ESTABLISHED | — | — | NOT SUPPORTED | — | NOT IMPLEMENTED | NOT DOCUMENTED – calibration writes are out of scope |
| Setup – Security / Audit Trail | Security level / audit events | `0x27` candidate for current security level | — | Signed byte (project parser) | 1 byte | Read-only | `services.device_service` | NOT IMPLEMENTED as screen view | UNVERIFIED – `0x27` gives current security level, not the complete audit trail |
| Setup – I/O setup (4 screens) | Input/output configuration | NOT ESTABLISHED | NOT ESTABLISHED | — | — | NOT SUPPORTED | — | NOT IMPLEMENTED | NOT DOCUMENTED – no confirmed screen-to-field mapping |
| Setup – Setup home screen | Setup menu/navigation | NOT ESTABLISHED | — | — | — | NOT SUPPORTED | — | NOT IMPLEMENTED | NOT DOCUMENTED – menu itself is not a field |
| Ticket Start | Ticket start / ticket printing state | `0x28` status candidate; `0x2C`/`0x2D` ticket retrieval | — | Message-specific | Variable | Read-only mapping only | `services.transaction_service` / ticket service | `/api/ticket` | UNVERIFIED – exact “Ticket Start” screen semantics and printer workflow need confirmation |

## 4. Known field definitions from the supplied manual

| Field | Manual name | Manual type | Project interpretation | Notes |
|---:|---|---|---|---|
| 0 | `ProductNumber_DL` | `LIST+0` | Product number/list value | Not necessarily a device model identifier |
| 2 | `GrossQty_NE` | `VOLUME` | Gross quantity | Implied decimal count from Field 39 |
| 3 | `NetQty_NE` | `VOLUME` | Net quantity | Implied decimal count from Field 39 |
| 4 | `FlowRate_NE` | `VOLUME` | Flow rate | Implied decimal count from Field 39; time basis/unit must be confirmed |
| 7 | `Temp_NE` | `SFLOAT+1` | Temperature | IEEE-754 float interpretation is implemented; scale/units require device context |
| 13 | `ShiftGross_NE` | `VOLUME` | Shift gross total | Candidate only for Endshift screen |
| 14 | `ShiftNet_NE` | `VOLUME` | Shift net total | Candidate only for Endshift screen |
| 15 | `ShiftDeliveries_NE` | Manual table entry | Shift delivery count | Confirm type/width dynamically |
| 22 | `SaleNumber` | Manual table entry | Sale/transaction number | Confirm type/width dynamically |
| 39 | `Decimals` | Manual table entry | Implied decimal places for VOLUME | Project reads this field to scale volume values |
| 262 | `LastGrossQty` | Manual table entry | Last gross quantity | Candidate for completed-delivery detail; physical binding unverified |
| 263 | `LastNetQty` | Manual table entry | Last net quantity | Candidate for completed-delivery detail; physical binding unverified |

The full field table in Revision L is model/software dependent. The table above is intentionally limited to fields relevant to current screen hypotheses and existing project code. Use the full manual and the live `0x7A` catalog before adding more mappings.

## 5. Payload, byte order and scaling

### Get Field Data (`0x20`)

Request payload after LCP message ID: one byte `fieldNum`. Response payload: `rc`, `devStatus`, then field bytes. The field-data width/type depends on the selected field. Do not parse all fields as integers.

### Numeric interpretation

- The manual describes multi-byte numeric values with the most-significant byte at the lowest address (big-endian). Intel-format data requires byte swapping.
- `VOLUME` uses a long integer with an implied decimal position specified by Field 39. Current project service interprets the measurement fields as signed 32-bit big-endian values and returns `Decimal(raw) / 10**decimals`. Verify this assumption against `0x7A` metadata and real-device samples before production.
- Field 7 is `SFLOAT+1`; the current service expects four bytes and decodes IEEE-754 big-endian float. Verify actual device metadata and temperature units on target firmware.
- Other data types must be decoded only after the LCR.iQ field-type mapping table and width have been implemented and reviewed. The `0x7A` catalog reports numeric type codes; a reviewed decoder registry is still required.

## 6. Phase 8.1 implementation additions

- `services.constants.MSG_GET_LCR_IQ_FIELD_PARAMETERS = 0x7A`.
- `DeviceService.get_lcr_iq_field_parameter_block(parameter, block)` reads one metadata block.
- `DeviceService.discover_lcr_iq_field_parameters()` reads parameter streams `0`, `1`, and `2` without assuming a fixed block size or field count; includes a safety guard and checks equal metadata lengths.
- `GET /api/device/field-parameters` exposes the discovered catalog as field number, type code, width and edit security level.
- No metadata write operation or device control command was added.

**Important:** the existing Fake Simulator does not yet emulate `0x7A`. Therefore this endpoint is not expected to succeed against the current simulator; it must be tested against a compatible physical LCR.iQ or an explicitly approved simulator fixture. An unsupported response must be treated as “not supported / unverified”, not as an empty field catalog.

## 7. Evidence required to close UNVERIFIED rows

For each physical screen, capture a clear photo showing the exact page title, labels, values and units. Record device model, LCR.iQ software/firmware version and security level. Then:

1. Read the device version and product identification.
2. Query `0x7A` parameters 0/1/2, preserve raw request/response frames and validate the discovered catalog.
3. For candidate fields, issue only approved read-only `0x20` requests and compare values with the screen.
4. Record byte width, signedness, endianness, scaling, unit and repeatability.
5. Update this table only after the screen value matches the decoded field on the target device.

Do not test configuration writes, calibration, pump, valve, relay or transaction deletion to complete this mapping.
