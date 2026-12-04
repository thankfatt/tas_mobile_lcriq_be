# Phase 8.1 – Physical Screen Mapping & Dynamic Field Metadata

## Objective

Continue from Phase 8 by documenting the supplied physical-screen inventory against the LCP Revision L manual and adding read-only discovery of LCR.iQ field metadata.

## Deliverables

- `docs/SCREEN_FIELD_MAPPING.md`: screen-to-field matrix, LCP request/response structure, data type/width rules, API properties, verification labels and evidence checklist.
- `services/constants.py`: `MSG_GET_LCR_IQ_FIELD_PARAMETERS = 0x7A`.
- `services/models.py`: immutable `FieldParameterCatalog` model.
- `services/device_service.py`: block-level metadata read and dynamic catalog discovery for parameter IDs 0 (type), 1 (width), 2 (edit security level).
- `api/app.py`: read-only `GET /api/device/field-parameters` endpoint.
- `tests/unit/services/test_field_parameter_discovery.py`: tests variable block handling without assuming field count or block width.

## Discovery behavior

The service requests sequential blocks beginning at zero for each of the three parameter streams. It stops when the device returns an empty metadata payload, enforces a maximum of 256 blocks and rejects mismatched stream lengths. This is a defensive implementation of the manual's variable-block guidance; confirm the empty-block terminator against the target firmware. The supplied Fake Simulator does not emulate 0x7A, so this endpoint is not verified against the simulator.

## Mapping status

Only LCP fields and message structures explicitly supported by the supplied Revision L manual are described as documented. Their binding to each physical screen remains `UNVERIFIED` until a screen photo/value is compared with a read-only device response. Setup, wireless, calibration, I/O and security/audit pages are not guessed or implemented as write operations.

## Test results

- Unit: 51 passed
- Integration: 44 passed
- API: 30 passed
- System: 5 passed
- Total: 130 passed, in separate pytest invocations.
- `python -m compileall -q .`: passed.

## Not verified

- Physical LCR.iQ connection and 0x7A behavior on the target firmware.
- Exact screen-to-field matching for the user's device.
- Windows execution and ReactJS contract.
- Any configuration write, calibration, pump, valve, relay or printer actuation.

## Handoff

Use `CODEX_HANDOFF_PHASE8_1.md` as the next-step brief. Preserve the mapping statuses; do not convert unverified candidates into confirmed mappings without device evidence.
