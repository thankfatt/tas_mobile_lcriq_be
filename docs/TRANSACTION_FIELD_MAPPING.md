# Transaction Record Mapping

`GET /api/v1/transactions/oldest` uses one read-only LCP `0x2A` request when explicitly enabled. `LCR_ENABLE_TRANSACTION_RECORD_READ` defaults to false. No ID selection or pagination is documented.

| Payload offset (hex) | Field | Type/width | Decoder | Evidence |
|---|---|---|---|---|
| 00 | Return code | UB/1 | Preserve raw. RC 125 meaning remains UNKNOWN/UNVERIFIED. | DOCUMENTED layout, UNKNOWN code meaning |
| 01 | Temperature | F/4 | IEEE-754 float | DOCUMENTED |
| 05 | Customer ID | UL/4 | Unsigned long | DOCUMENTED |
| 09 | Sale number | SL/4 | Signed long | DOCUMENTED |
| 0D | Gross | V/4 | Signed volume integer, decimal setting in record | DOCUMENTED |
| 11 | Net | V/4 | Signed volume integer, decimal setting in record | DOCUMENTED |
| 15 | Status | US/2 | Unsigned word | DOCUMENTED |
| 17 | Compensation type | UB/1 | Raw enum; semantics not decoded here | DOCUMENTED layout |
| 18 | Date format | UB/1 | Raw enum | DOCUMENTED layout |
| 19 | Decimals | UB/1 | Raw byte | DOCUMENTED layout |
| 1A | Product | UB/1 | Raw product identifier | DOCUMENTED layout |
| 1B | Quantity units | UB/1 | Raw enum | DOCUMENTED layout |
| 1C | Temperature scale | UB/1 | Raw enum | DOCUMENTED layout |
| 1D | Date/time | AZ/0x12 bytes | ASCIIZ | DOCUMENTED |

Source: LCP Internal Messages Revision L, printed p. 20 / PDF index 20. Field/frame parser verification: `PHASE4_1_TRANSACTION_PARSER_VERIFICATION.md`. Record buffer side effect is UNKNOWN and not device verified.
