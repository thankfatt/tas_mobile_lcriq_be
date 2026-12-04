# Measurement Field Mapping for LCR.iQ

This mapping records which requested measurements can be read from documented LCP fields, how the current service decodes them, and where the UI correspondence remains unverified. Screen labels alone are not used to invent Field IDs.

Evidence labels: `DOCUMENTED`, `CODE_VERIFIED`, `DEVICE_VERIFIED`, `INFERENCE`, `UNKNOWN`.

## LCP read mechanism

LCP Revision L, printed page 16, defines Get Field Data (`Message ID 0x20`): request payload is `msgID UB, fieldNum UB`; response payload begins with `rc UB, devStatus UB`, followed by field data whose size/type depends on the Field ID. All target IDs here are below 256 and therefore use the existing `DeviceService.get_field()` path and Message `0x20`. The endpoint reads all fields through the `DeviceService` held by one `DeviceRuntime.device_session`; the session context closes the TCP connection after success or exception.

Revision L page 15 says integers, longs and floats are stored with the most significant byte at the lowest address. The code consequently decodes multi-byte integer/float data as big-endian. Page 38 specifies `VOLUME` as a signed four-byte integer with decimal placement from Field 39, and `SFLOAT+n` as a signed four-byte floating-point value displayed to `n` decimal places. Page 15 identifies floating-point values as IEEE-754.

## Mapped fields

| API key / screen term | Field ID and LCP type | Width and byte order | Unit and conversion | Evidence |
|---|---|---|---|---|
| `gross_count` / Gross Count | Field 44 `GrossCount_NE`, `VOLUME` | 4-byte signed integer, big-endian | Scaled using Field 39; unit read from Field 38. Field 44 is documented as non-negative Gross quantity matching the electronic counter when temperature compensation is not active. | DOCUMENTED: LCP p. 29. CODE_VERIFIED: measurement decoder. UI label appears on Product Manual p. 97 and screen reference Figure 9; exact UI-to-field binding is not DEVICE_VERIFIED. |
| `net_count` / Net Count | Field 45 `NetCount_NE`, `VOLUME` | 4-byte signed integer, big-endian | Scaled using Field 39; unit read from Field 38. Field 45 is documented as non-negative and matching the electronic counter under the stated temperature-compensation/calibration conditions. | DOCUMENTED: LCP p. 29. CODE_VERIFIED. UI label: Product Manual p. 97 and screen reference Figure 9; exact binding is not DEVICE_VERIFIED. |
| `gross_quantity` / Gross Quantity | Field 2 `GrossQty_NE`, `VOLUME` | 4-byte signed integer, big-endian | Scaled using Field 39; unit read from Field 38. Negative values are retained because LCP says Field 2 can go negative. | DOCUMENTED: LCP p. 26. CODE_VERIFIED. Product Manual p. 94 describes the current gross delivery quantity; screen reference Figure 4 shows the label. UI-to-field correspondence is not DEVICE_VERIFIED. |
| `net_quantity` / Net Quantity | Field 3 `NetQty_NE`, `VOLUME` | 4-byte signed integer, big-endian | Scaled using Field 39; unit read from Field 38. LCP says it may be nonzero only when temperature compensation is active and can go negative. | DOCUMENTED: LCP p. 26. CODE_VERIFIED. Product Manual p. 94 describes current net delivery quantity; screen reference Figure 4 shows the label. UI-to-field correspondence is not DEVICE_VERIFIED. |
| `gross_totalizer` / Gross Totalizer | Field 17 `GrossTotal_WM`, `VOLUME` | 4-byte signed integer, big-endian | Scaled using Field 39; unit read from Field 38. | DOCUMENTED: LCP p. 27. CODE_VERIFIED. Product Manual pp. 94, 133 and screen reference Figure 4 describe/display the cumulative totalizer. Not DEVICE_VERIFIED. |
| `net_totalizer` / Net Totalizer | Field 18 `NetTotal_WM`, `VOLUME` | 4-byte signed integer, big-endian | Scaled using Field 39; unit read from Field 38. | DOCUMENTED: LCP p. 27. CODE_VERIFIED. Product Manual pp. 94, 133 and screen reference Figure 4 describe/display the cumulative totalizer. Not DEVICE_VERIFIED. |
| `flow_rate` / Flow Rate | Field 4 `FlowRate_NE`, `VOLUME` | 4-byte signed integer, big-endian | Scaled using Field 39. Unit is Field 38 per Field 41. Field 38 is List 4 (LCP pp. 29, 41); Field 41 is List 11 (pp. 29, 43). Unknown enum values remain UNKNOWN. | DOCUMENTED: LCP pp. 26, 29, 41, 43. CODE_VERIFIED. Product Manual p. 97 describes the read-only current flow rate; screen reference Figure 9 shows it. Not DEVICE_VERIFIED. |
| `prover_quantity` / Prover Quantity | Field 46 `ProverQty_WM`, `SFLOAT+3` | 4-byte signed IEEE-754 float, big-endian; displayed to 3 decimal places | The LCP field definition does not explicitly name the unit source. The API retains the numeric value but returns `unit: null`, `status: UNKNOWN`, and does not copy the screen example's `L`. | Field definition DOCUMENTED: LCP p. 29; type DOCUMENTED: p. 38. Code reads/decodes the field: CODE_VERIFIED. Product Manual p. 126 discusses entering a prover quantity during calibration; screen reference Figure 9 shows a diagnostics label. The exact Diagnostics screen-to-Field-46 binding is INFERENCE and not DEVICE_VERIFIED. |
| `temperature` / Temperature | Field 7 `Temp_NE`, `SFLOAT+1` | 4-byte signed IEEE-754 float, big-endian; displayed to 1 decimal place | Temperature unit is read from Field 35 `LIST+10`: 0 = Celsius, 1 = Fahrenheit (LCP pp. 28, 38, 43). Return Code 67 on Field 7 is surfaced as `UNAVAILABLE`; other field errors are not converted to zero. | DOCUMENTED: LCP pp. 26, 28, 38, 43. CODE_VERIFIED. Product Manual p. 128 says current temperature is read-only when a temperature probe is connected; screen reference Figure 9 shows `-- °C` in its supplied example. Not DEVICE_VERIFIED. |

### List decoding and scaling

- Field 39 is `LIST+14`, not a literal decimal count. LCP List 14 (p. 43): raw value 0 means two decimal places, 1 means one, and 2 means whole-number display. Both the versioned API and legacy `DeviceService.get_measurements()` use a shared mapping and apply `10^-places` to signed `VOLUME` integers. Unknown list values are not interpreted as an exponent and do not produce a scaled physical value.
- Field 38 is `LIST+4`, units: 0 gallon, 1 litre, 2 cubic meter, 3 pound, 4 kilogram, 5 barrel, 6 other (LCP pp. 29, 41). For value 6 the API reports `OTHER`, matching the documented category without inventing a specific unit.
- Field 41 is `LIST+11`: 0 per second, 1 per minute, 2 per hour (LCP pp. 29, 43). Flow Rate combines the documented Field 38 quantity unit with this time base.
- Field 35 is `LIST+10`: 0 Celsius, 1 Fahrenheit (LCP pp. 28, 43). The numeric temperature is not converted between scales.

## Fields left unresolved

| Requested term | Result | Evidence and reason |
|---|---|---|
| `density` / screen Raw Density | `UNKNOWN`; `sourceField: null`; no field is read | LCP Field 130 is `AvgDensity`, described as average fuel density during delivery, and Field 131 is `DensityUnits` (p. 34). The supplied screen says Raw Density and also shows Density State Not Present (screen reference Figure 9). The documents do not establish that Field 130 is the Diagnostics Raw Density value. Treating them as equivalent would be INFERENCE. |
| `raw_density_temperature` / Raw Density Temperature | `UNKNOWN`; `sourceField: null`; no field is read | The screen reference Figure 9 contains the label, but the reviewed LCP Field Numbers table does not define a field for Raw Density Temperature. No Field ID is assigned. |

The PDF does list Field 134 as `TEXT` describing density measurement status (LCP p. 34), but its field name and exact relationship to the screen's Density State are not specified in that table. Phase 2 does not read it or represent it as a confirmed mapping.

## Screen-reference limits

`LCR_iQ_SCREEN_REFERENCE.docx` says its images are UI evidence and do not prove an LCP Field ID. Figure 4 (Delivery Details 2/4) shows shift values, quantities and totalizers; Figure 9 (Diagnostics 1/7) shows counts, temperature, flow rate, prover quantity and density labels. Product Manual pages 94, 97, 126, 128 and 133 describe the corresponding UI concepts, but do not themselves supply the LCP wire mapping. No value from the screenshots is hardcoded in the service.

`docs/LCP_REFERENCE_ANALYSIS.md` covers Security and Audit Trail. It provides protocol background but does not define the measurement crosswalk above; the measurement IDs/types are taken from the Revision L Field Numbers table directly.

The legacy route `GET /api/device/measurements` retains its response structure and continues to call `DeviceService.get_measurements()`. Its Field 39 scaling now follows the same List 14 conversion as the versioned Measurement API. DeviceRuntime snapshots also use that corrected DeviceService method. The legacy `volume_decimals` value is the resolved decimal-place count (2, 1, or 0), not the raw enum index.
