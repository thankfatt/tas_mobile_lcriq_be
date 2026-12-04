# Codex Handoff – LCR.iQ Phase 8.1

## Current baseline

This ZIP is the Phase 8 integrated project plus Phase 8.1 additions. Start by reading:

1. `README.md`
2. `PHASE8_REPORT.md`
3. `PHASE8_1_REPORT.md`
4. `docs/SCREEN_FIELD_MAPPING.md`
5. `docs/PHASE8_WALKTHROUGH.md`

## Phase 8.1 changes

- Added LCP message constant `0x7A` for Get LCR.iQ Field Parameters.
- Added `FieldParameterCatalog` model.
- Added `DeviceService.get_lcr_iq_field_parameter_block(parameter, block)`.
- Added `DeviceService.discover_lcr_iq_field_parameters()` for parameter streams 0/1/2.
- Added read-only endpoint `GET /api/device/field-parameters`.
- Added unit test for variable metadata block discovery.
- Added `docs/SCREEN_FIELD_MAPPING.md` with explicit UNVERIFIED/NOT DOCUMENTED/NOT SUPPORTED states.

## Immediate Codex tasks

1. Review the 0x7A response handling against the exact target LCR.iQ firmware and confirm how end-of-catalog is indicated. Do not assume empty-block termination until verified.
2. Extend Fake Simulator with an opt-in 0x7A fixture only after the fixture metadata is clearly labeled synthetic. Keep physical and synthetic evidence separate.
3. Add tests for unsupported 0x7A, non-zero return code, mismatched metadata lengths and block-limit behavior.
4. Add a reviewed decoder registry that maps 0x7A type codes to data decoders. Do not infer type codes from field names.
5. Add field-reading endpoints only after each field's model support, width, signedness, byte order, scaling and unit are validated.
6. Update screen mapping only from actual screen photos plus matching read-only LCP responses.

## Safety constraints

- Read-only work only unless the device owner/vendor explicitly approves a controlled write test.
- Do not issue Set Field Data `0x21`, Extended Set Field `0x41`, Issue Command `0x24`, Activate Pump & Print `0x29`, Delete Transaction `0x2B`, calibration writes, I/O writes or security changes.
- Do not claim physical-device verification based on Fake Simulator tests.
- Do not expose the API to an untrusted network; authentication is not implemented.

## Test baseline

Run from project root:

```bash
python -m compileall -q .
python -m pytest tests/unit -q
python -m pytest tests/integration -q
python -m pytest tests/api -q
python -m pytest tests/system -q
```

Recorded baseline: 51 unit + 44 integration + 30 API + 5 system = 130 passing tests, executed as separate pytest commands on Linux/Python 3.13.5. Windows and physical hardware remain unverified.
