# Phase 4.2 – Transaction Read Capability

Research only. No device connection or LCP request was made.

## Protocol evidence (LCP Revision L)

| Message | Documented request/response | Capability / limits | Evidence |
|---|---|---|---|
| `0x2A` Get Transaction Record | Printed p. 20, PDF index 20. Request is one byte `msgID=2A`. Response payload: RC at 00; temperature F at 01 (4); customerID UL at 05 (4); saleNumber SL at 09 (4); gross V at 0D (4); net V at 11 (4); status US at 15 (2); compType UB at 17; dateFormat UB at 18; decimals UB at 19; product UB at 1A; qtyUnits UB at 1B; tempScale UB at 1C; dateTime AZ at 1D (12 hex bytes); total 2F hex bytes. | Explicitly retrieves the **oldest** transaction record. Request contains no ID/index. Documentation here does not define a “next record” selector, pagination, record count, ordering beyond oldest, or the RC for empty list. | DOCUMENTED |
| `0x2C` Get First Ticket Line | Printed p. 21, PDF index 21. Request only `msgID=2C`; response `[rc][n-byte ASCIIZ ticketText]`. | First line of the **last delivery ticket**, not a selected transaction record. Variable length. | DOCUMENTED |
| `0x2D` Get Next Ticket Line | Printed p. 21, PDF index 21. Request only `msgID=2D`; response `[rc][n-byte ASCIIZ ticketText]`. | Next line in ticket-line sequence. Documentation calls it “next” and distinguishes it from first line; it does not bind the stream to an arbitrary transaction ID. | DOCUMENTED |
| `0x2B` Delete Transaction Record | Printed p. 20, PDF index 20. Request only `msgID=2B`; response RC. | Deletes the oldest transaction. Destructive and excluded from read workflows. | DOCUMENTED |

The 0x2A data layout was separately verified and corrected in `PHASE4_1_TRANSACTION_PARSER_VERIFICATION.md`: offsets apply to response payload, beginning with RC, after LCP frame parsing has removed frame header/CRC.

## Existing implementation

- `TransactionService.get_oldest_transaction()` sends only `0x2A`, decodes the documented oldest record, returns `None` for project constant `RC_END_OF_TRANSACTION_LIST` (125), and does not call delete. The RC=125 meaning is CODE_VERIFIED by project constant/logic; the cited Revision L response table only labels RC generically, so this particular empty-list code is not established by that table.
- `TransactionService.read_ticket()` sends `0x2C` then sequential `0x2D` requests, stops at empty/nonzero next response or configured line cap. This reads the last-ticket text stream and is distinct from 0x2A. No printing command is used by this method.
- `GET /api/transactions` reads status, oldest transaction, and last-delivery fields in one DeviceRuntime session. It returns zero or one transaction. It does not ACK/delete or advance explicitly.
- `GET /api/ticket` calls the ticket-line reader in a DeviceRuntime session.
- `POST /api/transactions/acknowledge` calls `acknowledge_oldest_transaction()`, which reads oldest record and sends `0x2B` only after confirmation and sale-number match. It is destructive and must never be called from a read-only API.
- No transaction-specific API tests beyond Phase 4.1 parser layout tests were found in the inspected `tests/unit` tree.

## Capability conclusions

| Question | Finding |
|---|---|
| Can read oldest record? | Yes, DOCUMENTED by 0x2A; CODE_VERIFIED in service and existing GET route. |
| Can retrieve additional records? | Not established by the inspected message definition. Repeating 0x2A is documented as oldest; moving to another record is not specified here. UNKNOWN. |
| Select by transaction ID/index? | No selector parameter is present in 0x2A request. Unsupported by this message definition. |
| Pagination? | No index/cursor/count documented for 0x2A. UNKNOWN/unsupported by the documented request. |
| Detect end of records? | Project recognizes RC 125, but that mapping lacks confirmation in the cited Revision L table. UNKNOWN from document; CODE_VERIFIED in implementation. |
| Does reading advance transaction buffer? | 0x2A is described as getting the oldest; deletion is a separate 0x2B request. The documentation does not explicitly promise whether a read mutates internal state. No advancement is visible in the host code. INFERENCE that read itself does not advance; physical behavior UNKNOWN. |
| Ticket lines independent? | 0x2C/0x2D read first/next line of last delivery ticket; distinct from the 0x2A record layout. They are not an arbitrary transaction selector. |

## Recommended read-only API scope

Safely expose a single oldest-record read, returning at most one record, and clearly name it as oldest rather than history/paginated results. Optionally expose last-ticket lines separately through a ticket endpoint; do not imply those lines belong to an arbitrary transaction selected by the caller. Do not add `/transactions/{id}` or pagination until protocol evidence for selection/cursor is supplied. Preserve raw 0x2A payload and label uncertain metadata/empty-list codes appropriately.

## Evidence labels and outstanding verification

- **DOCUMENTED:** message purpose/layout stated in Revision L pages 20–21.
- **CODE_VERIFIED:** current service/routes follow 0x2A oldest read, 0x2C first and 0x2D next; ACK endpoint is explicitly separate.
- **INFERENCE:** a read does not advance the queue, based on the separate oldest/delete operations and no mutation in host read code; manual/device evidence does not explicitly confirm buffer behavior.
- **UNKNOWN:** exact end-of-available-record RC in Revision L, whether firmware offers an undocumented successor mechanism, concurrent host/client effects, record retention and physical firmware behavior.

No code changed and no tests were run in this research task. No ACK, delete, clear, print, or other LCP operation was invoked.
