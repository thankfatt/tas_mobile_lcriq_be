# Phase 4.1 – Transaction Record Parser Verification

## Documentation evidence

LCP Internal Messages Revision L, printed p. 20 / PDF index 20, table “Return from Get Transaction Record” defines total length `2F` and these payload offsets/sizes (the table expresses numeric offsets/sizes in hexadecimal):

| Offset (hex) | Size (hex) | Field | Type |
|---:|---:|---|---|
| 00 | 01 | rc | UB |
| 01 | 04 | temperature | F |
| 05 | 04 | customerID | UL |
| 09 | 04 | saleNumber | SL |
| 0D | 04 | gross | V |
| 11 | 04 | net | V |
| 15 | 02 | status | US |
| 17 | 01 | compType | UB |
| 18 | 01 | dateFormat | UB |
| 19 | 01 | decimals | UB |
| 1A | 01 | product | UB |
| 1B | 01 | qtyUnits | UB |
| 1C | 01 | tempScale | UB |
| 1D | 12 | dateTime | AZ |

The table totals `0x2F` bytes = 47 decimal bytes. `dateTime` spans offsets `0x1D..0x2E` (29..46 decimal), exactly 18 bytes. The table is the response data layout including return code at offset zero; it does not include LCP frame sync/address/status/CRC bytes. The document does not explicitly state “zero-based” in this table, but the contiguous offsets starting at 00, field sizes, and total of 2F are internally consistent with zero-based offsets.

## TCP/frame byte path

LCP stream parser returns an `LCPFrame`; frame `data` excludes frame headers and CRC. `LCPResponse.payload` returns `frame.data` directly (`lcp/client.py`). `TransactionService` indexes this payload. Therefore byte 0 is response return code, not frame status or Message ID; request Message ID 0x2A is in the outgoing request and is not part of returned payload.

## Existing parser and correction

Before correction the parser required 41 bytes and extracted `payload[29:41]`. Decimal 29 is offset `0x1D`; decimal slice endpoint 41 treated `0x12` as decimal 12. In the LCP table, `0x12` is hexadecimal 18. The old minimum check and slice were therefore too short by six bytes. The parser now requires 47 (`0x2F`) bytes and reads `[0x1D:0x1D+0x12]`. Extra trailing bytes remain accepted/preserved because the documentation gives a total record size but does not state that longer payloads must be rejected.

| Byte indexes (decimal) | Documented meaning | Existing parser before | Result |
|---|---|---|---|
| 0 | RC | payload[0] | Correct |
| 1–4 | Temperature F | `>f` at 1 | Correct offset/width |
| 5–8 | Customer ID UL | `>I` at 5 | Correct offset/width |
| 9–12 | Sale number SL | `>i` at 9 | Correct offset/width |
| 13–16 | Gross V | `>i` at 13 | Correct offset/width |
| 17–20 | Net V | `>i` at 17 | Correct offset/width |
| 21–22 | Status US | `>H` at 21 | Correct offset/width |
| 23 | Compensation type UB | byte 23 | Correct |
| 24 | Date format UB | byte 24 | Correct |
| 25 | Decimals UB | byte 25 | Correct |
| 26 | Product UB | byte 26 | Correct |
| 27 | Quantity units UB | byte 27 | Correct |
| 28 | Temperature scale UB | byte 28 | Correct |
| 29–46 | Date/time AZ, 18 bytes | `payload[29:41]`, 12 bytes | Incorrectly truncated; corrected to 29:47 |

## Tests and outcome

Added deterministic layout tests using the documented 47-byte length and field boundary. They cover exact length, 46-byte truncation, complete date-time extraction, and extra trailing bytes. Fixture values are structural sentinels, not claims about actual device values or date syntax.

The minimum length is now 47. Responses shorter than this are invalid; responses with extra bytes are accepted and raw payload retained. No parser changes were made for unrelated decoding semantics.

The parser is reusable for a read-only oldest-transaction API with respect to byte layout. This does not establish record ordering beyond “oldest”, pagination, physical-device support, or ticket-line relation. `0x2C` returns the first line of the last delivery ticket; `0x2D` returns the next line (LCP p. 21 / PDF index 21), a distinct ticket presentation stream, not a selected transaction's details. `0x2B` is Delete Transaction and is excluded.
