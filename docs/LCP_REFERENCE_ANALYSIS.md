# LCP Reference Analysis: Security and Audit Trail

## Extraction audit

| Reference | Printed pagination | Pages extracted with text | Empty-text pages |
|---|---:|---:|---|
| `1042767266-LCR-API-Internal-Messages-for-LCP.pdf` (Revision L) | 62 | 62 | None |
| `LCR.iQ & MASTERLOAD.iQ Product Manual 03SEP2019 lores.pdf` (Rev 06AUG2019) | 180 | 180 | None |

The PDF page numbers below are the printed page numbers and match the 1-based PDF page index in these files. OCR was not needed for text extraction. The two JPEG references were viewed; they provide UI labels/examples, not protocol evidence.

## Protocol facts relevant to Security

| Message / Field | Request / response and meaning | Evidence |
|---|---|---|
| `0x20` Get Field Data | Request: `msgID UB=0x20`, `fieldNum UB`; response: `rc UB`, `devStatus UB`, `fieldData` variable by field. | LCP p. 16 |
| `0x40` Get Extended Field Data | Request: `msgID UB=0x40`, `fieldNum US` (16-bit unsigned); response: `rc UB`, `devStatus UB`, variable field data. | LCP p. 21 |
| `0x7A` Get LCR.iQ Field Parameters | Request: `msgID UB`, `param UB`, `block UB`; response: `rc`, `devStatus`, `n` metadata bytes. Params 0/1/2 are type/width/edit security; increment blocks until returned bytes sum to field count; block size is device-selected. | LCP pp. 23-24 |
| `0x27` Get Security Level | Request: one byte message ID; response `rc UB`, `devStatus UB`, `security SB`, total 3. | LCP p. 18 |

LCP page 60 defines security values 0x00-0x04 and notes 0x80 is the active-delivery bit, making the signed security result negative. The project converts the final payload byte as signed (`services/device_service.py:76-87`): CODE_VERIFIED. It does not decode it to the full Security settings screen.

## Security field facts

- Field 19 date format (`LIST+3`) and Field 20 date (`DATE`): LCP p. 27. List 3 values 0/1 are MM/DD/YY and DD/MM/YY: p. 41.
- Field 42 calibration event counter and Field 43 configuration event counter: LCP p. 29. Field 50 CalibrationNumber counts entries into calibration mode: p. 30. Product Manual screen’s “Calibration #” wording is on printed p. 137; exact binding to Field 42 or 50 is not explicit, so binding remains INFERENCE.
- Field 73 Security (`LIST+13`) returns locked/unlocked status: LCP p. 31; List 13 values 0/1: p. 43.
- Field 80 Serial ID is hardware board identifier (`TEXT`): LCP p. 32; Product Manual p. 137 describes main-board serial.
- Field 81 contains stored user key (`TEXT`); Field 72 is the user-key interaction field: LCP pp. 31-32. Product Manual p. 137 says key retrieval is only through factory-calibration mode. Do not expose keys via the app absent a separately approved security design.
- Field 74 Factory Key is documented as a SET field to enter factory security: LCP p. 31. Product Manual p. 139 refers key access to Liquid Controls. No read behavior is established.
- Field 82 LCRReset is a destructive SET field; setting 0 resets fields: LCP p. 32. List 24 choices include Clear All/No/Rebuild: p. 39. Never SET.
- Field 99 Language is text for lap-pad display in RS-232 mode: LCP p. 33. Exact match to screen language setting is not established.
- Field 275 MenuAccessProtection is `LIST1000+5`: LCP p. 37. List 105 values 0/1/2 are no protection/Main Menu/Setup Menu: pp. 40, 55.
- No Maintenance Key field was found in LCP field table pp. 26-37. Status UNKNOWN.

Product Manual Security section (printed pp. 136-139) defines UI meaning for date, calibration number, serial ID, user key/security, menu protection, reset fields, and factory key access. It does not provide the LCP message/field mappings. The Security image independently shows labels and example display values, not actual current API values.

## Audit Trail result

No LCP Message ID, request/response layout, record schema, event-code table, record count, ordering, or pagination for Audit Trail was found in the Revision L document. Product Manual p. 136 mentions Audit Trails in the context of Security access controls, but does not define a protocol read mechanism. The Audit Trail image shows rows visually, but does not identify their encoded fields. Therefore Audit Trail wire mapping remains UNKNOWN; do not substitute Get Transaction Record (`0x2A`) or ticket lines (`0x2C`/`0x2D`).

## Source-code cross-check

- `services/constants.py:10`, `services/device_service.py:76-87`, `api/app.py:327-332`: CODE_VERIFIED implementation of `0x27` read only.
- `services/device_service.py:119-203`: CODE_VERIFIED standard/extended field reads and `0x7A` metadata discovery.
- Current project mapping (`docs/SCREEN_FIELD_MAPPING.md`) states Security/Audit Trail full screen view is not implemented and warns that `0x27` is only the current security level.
- Prior real-device report (`REAL_DEVICE_TEST_REPORT.md`) records HTTP 409 for the old security-level route without response body/raw frame. This is not DEVICE_VERIFIED mapping for the Security screen.

## Implementation readiness

Read-only candidates supported by documented field/message definitions: 19, 20, 50, 73, 80, 99, 275, 82. Confirm device metadata/type/width and firmware support; DATE/TEXT decoding and the Field 50 screen binding need care. Avoid returning sensitive key values (72/81/74). No Audit Trail endpoint is justified until its protocol is specified. No DEVICE_VERIFIED results are claimed here.
