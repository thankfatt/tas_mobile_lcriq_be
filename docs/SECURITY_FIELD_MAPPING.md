# Security Screen Field Mapping

Evidence labels: `DOCUMENTED` = named/defined in a source document; `CODE_VERIFIED` = present in current source; `DEVICE_VERIFIED` = confirmed on physical device; `INFERENCE` = reasoned mapping, not confirmed; `UNKNOWN` = no reliable mapping/evidence.

## Security screen fields

LCP Field Data requests use Get Field Data `0x20` for one-byte field numbers, or Get Extended Field Data `0x40` for a 16-bit field number. Responses are `rc`, `devStatus`, then field bytes; field byte width/type is field-dependent (LCP Internal Messages, printed pp. 16, 21). Do not use Set Field Data `0x21` or `0x41` for these reads.

| Screen label / API property | LCP mapping | Type / width / decoding | Status and evidence |
|---|---|---|---|
| Date Format / `date_format` | Field 19 `DateFormat_UL` | `LIST+3`, one field value byte; List 3: 0=MM/DD/YY, 1=DD/MM/YY. Field payload byte ordering is not applicable. | DOCUMENTED: LCP pp. 27, 41; Product Manual printed p. 137. Screen image shows DD/MM/YY, but that image value is not a live-device reading. |
| Current Date / `current_date` | Field 20 `Date_UL` | `DATE`; width/encoding not established by the cited field table excerpt. Do not parse until the DATE encoding definition is applied. | DOCUMENTED as field meaning: LCP p. 27; Product Manual p. 137. Wire decoding UNKNOWN pending full data-type definition. |
| Calibration # / `calibration_number` | Field 50 `CalibrationNumber_NE`; possibly also event counter Field 42 | Field 50 is `LONG`, count of entries into calibration mode. Field 42 is a distinct `LONG` count of calibration events. | DOCUMENTED: LCP pp. 29-30; Product Manual p. 137 calls screen item Calibration #. Which counter the target screen binds to is INFERENCE; confirm screen/source firmware binding before API mapping. |
| Serial ID / `serial_id` | Field 80 `SerialID_FL` | `TEXT`; identifier of hardware board. Width/termination rules must follow TEXT encoding. | DOCUMENTED: LCP p. 32; Product Manual p. 137 says main-board serial. Screen image displays an example value only. |
| Maintenance Key / `maintenance_key` | None found | — | UNKNOWN: no corresponding field/property was found in LCP field table pp. 26-37 or Product Manual Security section pp. 136-139. Do not alias to User Key. |
| User Key / `user_key` | Field 81 `UserSetKey_FL` stores key; Field 72 `UserKey_DL` is used to unlock/change it | Both `TEXT`. Field 72 has write-trigger semantics; Field 81 contains the stored key. Do not read/expose key until access and disclosure are explicitly approved. | DOCUMENTED: LCP p. 31 (72), p. 32 (81); Product Manual p. 137 says key is retrievable only through factory-calibration mode. Readability/security exposure through ordinary read request is not established. |
| User Security / `user_security` | Field 73 `Security_UL` | `LIST+13`; 0=Locked, 1=Unlocked (LCP p. 43). | DOCUMENTED: LCP pp. 31, 43; Product Manual p. 138. |
| Language / `language` | Field 99 `Language_NE` | `TEXT`; manual says language text displayed on lap pad in RS-232 mode. Exact match to screen’s Language setting is not established. | DOCUMENTED field meaning: LCP p. 33. Screen mapping is UNKNOWN; Product Manual Security section does not define this field binding. |
| Menu Access Protection / `menu_access_protection` | Field 275 `MenuAccessProtection` | `LIST1000+5`; extended field read (`0x40`, field number 275). List 105: 0=no protection, 1=protect Main Menu, 2=protect Setup Menu. | DOCUMENTED: LCP pp. 37, 40, 55; Product Manual p. 138. |
| Reset Register Fields / `reset_register_fields` | Field 82 `LCRReset_FL` | `LIST+24`; setting 0 resets all fields. List 24 defines Clear All/No/Rebuild (LCP p. 39). Because the field has destructive set semantics, only GET could be considered; returned value-to-screen display mapping is not explicitly documented. | DOCUMENTED field and destructive write meaning: LCP p. 32, list p. 39; Product Manual pp. 138-139. Read-value interpretation UNKNOWN. Never SET. |
| Factory Key / `factory_key` | Field 74 `FactoryKey_AE` | `TEXT`; documented as a SET field that enters factory security when correct key is written. No safe GET behavior documented. | DOCUMENTED write behavior: LCP p. 31. Product Manual p. 139 directs users to Liquid Controls for information/access. Do not read or expose as an API value. |
| Security Level / `security_level` | Message `0x27` Get Security Level | Response `rc: UB`, `devStatus: UB`, `security: SB`, total 3 bytes (LCP p. 18). Signed byte. Enumerated state meanings are in LCP p. 60; high bit indicates active delivery. | DOCUMENTED protocol; CODE_VERIFIED parser and route (`services/device_service.py:get_security_level`, `api/app.py:/api/device/security-level`). DEVICE_VERIFIED not established by the current evidence; previous report says HTTP 409 but body/raw frame was not captured (`REAL_DEVICE_TEST_REPORT.md`). This is not the whole Security screen. |

## Source / device evidence

- The Security image shows labels and example values; it cannot establish field IDs, encoding, or current values. Do not hardcode its contents.
- Current project code supports `0x20`, `0x40`, and `0x7A` field metadata reads and `0x27` security-level read. It does not currently provide a Security-screen API (see `services/constants.py`, `services/device_service.py`, `api/app.py`).
- `0x7A` yields field type, width, and edit-security metadata by parameter 0/1/2; it does not provide the screen labels themselves (LCP pp. 23-24).

## Readiness

Candidates for a read-only API after device metadata/firmware confirmation: fields 19, 20, 50, 73, 80, 99, 275, and 82 (the last two use extended field access). Keep key fields 72/74/81 excluded from user-facing JSON. Confirm Field 50 vs 42 screen binding and DATE/TEXT encodings first. No field here is DEVICE_VERIFIED by the referenced test report.
