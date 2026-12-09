# Delivery Details – LCP Field Mapping

Research-only mapping for the LCR.iQ Delivery Details screens. Source PDFs were extracted with pypdf; PDF index is 1-based. Printed page numbers below are taken from the LCP page footer or Product Manual table of contents/page heading; where the extracted page has no printed number, that is stated explicitly.

LCP `Get Field Data` is Message `0x20` (Revision L printed p. 13, PDF index 13); request includes one-byte field number. `Get Extended Field Data` is `0x40` for legacy extended fields. Relevant fields below are in the ordinary field table and therefore candidate reads use `0x20`. Type widths: TEXT/DATE/TIME are ASCIIZ variable-width; LONG and VOLUME are signed 4-byte; LIST is unsigned 1-byte (LCP printed p. 38, PDF index 38). VOLUME uses Field 39 List 14 scaling (LCP pp. 29, 43; PDF indexes 29, 43). Existing helper: `services/volume_scaling.py`.

## Confirmed / documented mappings

| Screen Field | LCP Field | Message ID | Data Type | Width | Decoding | Source Page | Evidence Status |
|---|---|---:|---|---|---|---|---|
| Product Number | 0 `ProductNumber_DL` | 0x20 | LIST+0 | 1 byte | Raw 0..15 explicitly map to displayed product numbers 1..16 (LCP List 0, p. 41). Out-of-range values preserve raw and display UNKNOWN. | LCP pp. 26, 41 / PDF 26, 41; Manual p. 86 / PDF 88 | DOCUMENTED |
| Product Type | 94 `ProductType_WM` | 0x20 | LIST+2 | 1 byte unsigned | Decode with List 2: 0 Ammonia, 1 Aviation Fuel, 2 Distillate, 3 Gasoline, 4 Methanol, 5 LPG, 6 Lubricating Oil, 7 No Product Type Associated. Preserve raw code; unknown codes remain `Unknown Product Type`. This identifies fuel/product classification, not Product Number. | LCP p. 28 / PDF 28; List 2 p. 41 / PDF 41 | DOCUMENTED; newly read, not device-verified |
| Gross Preset | 5 `GrossPreset_PL` | 0x20 | VOLUME | 4 bytes signed | Apply Field 39 decimal places; current delivery gross preset. | LCP p. 26 / PDF 26; Manual p. 86 / PDF 88 | DOCUMENTED |
| Net Preset | 6 `NetPreset_PL` | 0x20 | VOLUME | 4 bytes signed | Apply Field 39; current delivery net preset. | LCP p. 26 / PDF 26; Manual p. 86 / PDF 88 | DOCUMENTED |
| Preset Type | 27 `PresetType_DL` | 0x20 | LIST+7 | 1 byte | Exact raw map: 0 Clear, 1 Multiple, 2 Retain, 3 Inventory, 4 Required. Applies when Field 5 or 6 is nonzero. Do not use List 1. | LCP p. 28 / PDF 28 and p. 42 / PDF 42; Manual p. 86 / PDF 88 | DOCUMENTED |
| Shift Deliveries / Deliveries | 15 `ShiftDeliveries_NE` | 0x20 | LONG | 4 bytes signed | Number of deliveries in current shift; per-product counter. Read only; never set Field 16. | LCP p. 27 / PDF 27; Manual p. 92 / PDF 94 | DOCUMENTED |
| Shift Gross | 13 `ShiftGross_NE` | 0x20 | VOLUME | 4 bytes signed | Apply Field 39; per-product gross quantity for current shift. | LCP p. 26 / PDF 26; Manual p. 92 / PDF 94 | DOCUMENTED |
| Shift Net | 14 `ShiftNet_NE` | 0x20 | VOLUME | 4 bytes signed | Apply Field 39; per-product net quantity for current shift. | LCP p. 26 / PDF 26; Manual p. 92 / PDF 94 | DOCUMENTED |
| Net Quantity | 3 `NetQty_NE` | 0x20 | VOLUME | 4 bytes signed | Apply Field 39; current delivery net quantity. | LCP p. 26 / PDF 26; Manual p. 92 / PDF 94 | DOCUMENTED |
| Gross Quantity | 2 `GrossQty_NE` | 0x20 | VOLUME | 4 bytes signed | Apply Field 39; current delivery gross quantity. | LCP p. 26 / PDF 26; Manual p. 92 / PDF 94 | DOCUMENTED |
| Net Totalizer | 18 `NetTotal_WM` | 0x20 | VOLUME | 4 bytes signed | Apply Field 39; cumulative net quantity for current product. | LCP p. 27 / PDF 27; Manual pp. 92–93 / PDF 94–95 | DOCUMENTED |
| Gross Totalizer | 17 `GrossTotal_WM` | 0x20 | VOLUME | 4 bytes signed | Apply Field 39; cumulative gross quantity for current product. | LCP p. 27 / PDF 27; Manual pp. 93 / PDF 95 | DOCUMENTED |
| Product Name | UNKNOWN | — | — | — | Manual describes a Product Name on setup (PDF 129; printed page number not visible in extracted page). LCP Field 1 is ProductCode and Field 11 is ProductDescriptor, both described for delivery ticket; neither is documented as the screen Product Name source. | Manual PDF 129; LCP p. 26 / PDF 26 | UNKNOWN |
| Weight Preset | UNKNOWN | — | — | — | Manual describes this UI field (PDF 88; printed p. 86 per TOC), but no corresponding LCP field definition was found. Do not substitute Fields 5/6. | Manual printed p. 86 / PDF 88; LCP field table pp. 26–37 searched | UNKNOWN |
| Shift Start | 70 `ShiftStart_NE` is a candidate only | 0x20 candidate | TEXT | ASCIIZ, variable | LCP explicitly defines Field 70 as date and time the current shift started. Manual separately describes the screen as read-only current shift start time/date. Exact screen binding is not explicit in LCP, so candidate is not treated as confirmed. | LCP p. 31 / PDF 31; Manual PDF 93 (printed page number not shown in extracted text) | INFERENCE |
| Auxiliary Outputs (screen page 2/4) | UNKNOWN | — | — | — | Manual describes product-specific Auxiliary 1/2 output settings, but no LCP field definition linking them to this screen label was found. Do not conflate with physical I/O board output pins shown in wiring schematic. | Manual PDF 91–93; LCP field table pp. 26–37 | UNKNOWN |
| Product Price / Price Preset | UNKNOWN for this screen | — | — | — | Manual documents a Price Preset UI on Delivery Details 1/4 (PDF 89) and price/tax setup concepts. LCP Fields 61–63 are Price/Unit, Tax/Unit and Percent Tax (LCP p. 30 / PDF 30), not explicitly the displayed preset. Do not equate them. | Manual PDF 89–90; LCP p. 30 / PDF 30 | UNKNOWN |

## Additional documented price fields (not established as screen mapping)

| LCP field | Definition | Read details | Evidence |
|---|---|---|---|
| 61 `PricePerUnit_DL` | Price charged per unit delivered | Message 0x20; SFLOAT+4, 4-byte IEEE-754 per LCP type table p. 38 | DOCUMENTED, but relationship to Delivery Details price preset is UNKNOWN |
| 62 `TaxPerUnit_DL` | Tax charged per unit delivered | Message 0x20; SFLOAT+4, 4-byte IEEE-754 | DOCUMENTED, screen mapping UNKNOWN |
| 63 `PercentTax_DL` | Percent tax per monetary unit | Message 0x20; SFLOAT+4, 4-byte IEEE-754 | DOCUMENTED, screen mapping UNKNOWN |
| 64 `DiagnosticMessages_AE` | Diagnostic-message index mechanism | LIST+16; not an auxiliary output mapping | DOCUMENTED, unrelated to the screen's Auxiliary Outputs |
| 70 `ShiftStart_NE` | Date/time current shift started | Message 0x20; TEXT/ASCIIZ variable width | DOCUMENTED as protocol field; screen correspondence remains inference |

## Width / encoding notes and implementation boundary

Revision L p. 38 defines TEXT as ASCIIZ, LONG and VOLUME as signed 4-byte values, LIST as unsigned one-byte index, and SFLOAT+n as 4-byte IEEE-754 float. Multi-byte numeric byte order is most-significant byte first (LCP p. 15). Product Name, Weight Preset, displayed price preset, and Auxiliary Outputs have no confirmed protocol mapping. No mapping here is DEVICE_VERIFIED. Reading Field 16 is not required; writing it clears shift data and is expressly excluded.
