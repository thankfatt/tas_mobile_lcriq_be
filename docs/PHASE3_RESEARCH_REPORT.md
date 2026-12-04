# Phase 3 Delivery Details – Research Report

## Sources checked

- LCP Internal Messages Revision L, extracted text and original PDF.
- LCR.iQ & MASTERLOAD.iQ Product Manual, extracted text and original PDF.
- `docs/SCREEN_FIELD_MAPPING.md`, `docs/MEASUREMENT_FIELD_MAPPING.md`, existing services/constants.

LCP ordinary field access uses Get Field Data `0x20` (Revision L p. 13). All confirmed field IDs in this report are below 256. VOLUME values use signed 4-byte encoding and Field 39 decimal placement (LCP pp. 29, 38, 43); project already has `services/volume_scaling.py`. This research did not change Python source or access the device.

## Screen findings

Confirmed protocol and screen concepts: Product Number (Field 0); Gross/Net Preset (5/6); Preset Type (27, LIST+7); shift deliveries (15); Shift Gross/Net (13/14); current Gross/Net Quantity (2/3); Gross/Net Totalizer (17/18). Full mapping, encoding, and separate printed/PDF page references are in `DELIVERY_DETAILS_FIELD_MAPPING.md`.

Important corrections and unresolved items:

- Preset Type is Field 27 `PresetType_DL LIST+7` (LCP p. 28). List 7 contains preset behavior options (LCP p. 42); List 1 means preset types allowed and is a different setting.
- Product Name has no confirmed field. Fields 1 and 11 are explicitly Product Code and Product Descriptor for delivery tickets, not proven screen Product Name fields.
- Weight Preset appears in the Product Manual, but no LCP field mapping was found.
- Shift Start has a plausible protocol field: Field 70 `ShiftStart_NE TEXT`, defined as date/time current shift started (LCP p. 31). Manual page 2/4 describes the same concept; absent an explicit screen-to-field statement in LCP, this is INFERENCE pending device/screen confirmation.
- Auxiliary 1/2 settings are described in the Product Manual, while the manual's schematic also labels physical auxiliary outputs. No field mapping ties those to the page 2/4 field; mark UNKNOWN and do not read I/O status by guessing.
- LCP Fields 61–63 document price/unit, tax/unit, percent tax, but do not establish that they represent the visible Price Preset. Screen mapping remains UNKNOWN.
- Field 16 `ClearShift_DL` is state-changing when set; do not write it or include it in read implementation.

## Readiness decision

**RESEARCH PARTIALLY COMPLETE – SOME FIELDS READY.** A read-only implementation may proceed for the confirmed fields listed above, using Message 0x20 and the documented decoders. Product Name, Weight Preset, Auxiliary Outputs, and displayed price preset remain blocked pending an explicit mapping source. Shift Start should remain UNKNOWN in the API until its screen correspondence is confirmed. No field has been verified on physical hardware as part of this research.
