# Device Status API Mapping — Phase 1

Evidence labels: `DOCUMENTED`, `CODE_VERIFIED`, `DEVICE_VERIFIED`, `INFERENCE`, `UNKNOWN`.

## API

`GET /api/v1/device/status` calls the existing DeviceRuntime session manager, reads one Message `0x23` Get Machine Status response, then closes the request-scoped session. Existing `GET /api/device/status` is unchanged. No hardware test has been performed for this endpoint.

## LCP request/response

LCP Internal Messages Revision L, printed p. 17: request payload is one unsigned byte `msgID=0x23`. Response payload is `rc: UB`, `devStatus: UB`, `prnStatus: UB`, `delStatus: US`, `delCode: US`, total 7 bytes. Words are unsigned 16-bit big-endian as specified by the LCP data type definitions (p. 15). The existing `DeviceService.get_machine_status()` parses `>BBBHH` and validates the payload length: CODE_VERIFIED.

## Mappings

| UI / requested field | Source bytes/bits | Interpretation | Evidence |
|---|---|---|---|
| Machine/register state | `devStatus & 0x70` | 0x10 STOP; 0x20 end-delivery; 0x30 auxiliary; 0x40 shift; 0x50 calibrate; 0x60 wait-for-no-flow; 0x00 is labeled run state only in context. | DOCUMENTED: LCP p. 59. Code decodes defined values; CODE_VERIFIED. |
| Switch position | `devStatus & 0x07` | Run, Stop, Print, Shift Print, Calibrate; values 0-5 listed. | DOCUMENTED: LCP p. 59. |
| Register error flag | `devStatus & 0x80` | Indicates an LCR error; consult status words for detail. | DOCUMENTED: LCP p. 59. |
| Delivery state | `delCode` bits: 0x0400 starting, 0x0800 queued, 0x0008 active, 0x0004 flow active | ACTIVE/STARTING/QUEUED are direct flags. `ACTIVE_NO_FLOW` means delivery active with flow bit clear; does not claim paused. IDLE means active/starting/queued bits all clear. | Bit meanings DOCUMENTED: pp. 13, 57. The aggregate labels/order are code-level combination rules: INFERENCE. |
| Delivery request | `delStatus` bit `0x0400` | Exposed separately as `delivery_requests.end_request`. It does not change `delivery_state`; therefore `delivery_state.value` can remain `IDLE` while `end_request` is true. The bit indicates a request to end the current delivery; the document says this occurs when a delivery is active and Command #2 or #6 is issued. It is not itself a decoded machine state. | DOCUMENTED: LCP Revision L, printed p. 58. API object and separate presentation: CODE_VERIFIED. |
| Register State screen flags | `delCode` and `delStatus` documented bits | API returns the subset implemented in `register_state_flags` and `error_flags`; fields not mapped below remain unsupported. | DOCUMENTED bit definitions: pp. 13-14, 57-58. |
| Pulser Error | `delStatus & 0x0040` | Delivery terminated due to too many pulser reversals. | DOCUMENTED: LCP p. 58. |
| Temperature errors | `delStatus & 0x0002`, `0x0010` | Temperature hardware error; temperature outside compensation range. Returned separately plus a convenience OR flag `temperature_error`. | DOCUMENTED: LCP p. 58. The combined convenience label is INFERENCE. |
| Power Fail Error | `delStatus & 0x0800` | Delivery terminated due to power failure >15 seconds. | DOCUMENTED: LCP p. 58. |
| Configuration Event | `delCode & 0x2000` | Configuration event has occurred. | DOCUMENTED: LCP p. 57. |
| Calibration Event | `delCode & 0x4000` | Calibration event has occurred. | DOCUMENTED: LCP p. 57. |
| W&M Mode Active | no confirmed bit mapping | Returned as null/UNKNOWN; not inferred from switch or calibration state. | UNKNOWN in LCP mapping reviewed; screen label exists in the user reference document. |
| Printer status | `prnStatus` byte in Message `0x23` response | Retains both compatibility field `value` and explicit `raw`. `flags` decodes only documented bits: `0x01` delivery ticket request; `0x02` shift ticket request; `0x04` diagnostic ticket request; `0x08` user print request; `0x10` out of paper; `0x20` no print processor online; `0x40` print processor error or data access error during current print request; `0x80` print processor has begun printing a ticket or user print request (`printing_started`). Clear flags do not imply printer ready. Invalid/missing byte returns `status: UNKNOWN`, `flags: null`. | Bit definitions DOCUMENTED: LCP Revision L, printed p. 59. Decoder and invalid-input behavior: CODE_VERIFIED. Not DEVICE_VERIFIED. |

The Product Manual says Diagnostics Screen 2/6 shows Register State flags and describes active/inactive/error colors, but does not map UI flags to LCP bits (printed p. 98). The supplied screen reference lists those labels but explicitly warns not to infer bits from layout. It is used only to identify candidate UI labels; not as protocol proof.

## Fields deliberately not claimed

The documented LCP status words do not establish mappings here for Digital Valve Test, I/O outputs, real-time clock, NVRAM, all screen-specific Register State flags, or W&M Mode Active. No guessed flags are added. This route does not query Delivery/Transaction APIs or issue any control/write command.

## Implementation status

- Message parse: CODE_VERIFIED in `DeviceService.get_machine_status()`.
- New decode and endpoint: CODE_VERIFIED by unit tests; not DEVICE_VERIFIED.
- Real-device test: not run. Compare API output to the physical Diagnostics screen only after TCP preflight succeeds and operator confirms safe status.
