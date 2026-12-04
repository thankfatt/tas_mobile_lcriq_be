# Audit Trail Mapping

Evidence labels: `DOCUMENTED`, `CODE_VERIFIED`, `DEVICE_VERIFIED`, `INFERENCE`, `UNKNOWN` are used as defined in `SECURITY_FIELD_MAPPING.md`.

## Screen structure observed

The reference photo `docs/references/Audit_Screen.jpg` shows a title “AUDIT TRAIL”, a vertical list with rows visually formatted like `date time event, value_1, value_2`, a navigation indicator, and Home/Close/Print controls. The visible example event text is `Service`. The image establishes UI shape only; it does not prove protocol field layout, event definitions, ordering, history size, or pagination. Status: DOCUMENTED as image observation; protocol interpretation UNKNOWN.

## LCP document search

The complete 62-page `1042767266-LCR-API-Internal-Messages-for-LCP.pdf` was text-extracted; all 62 pages contained extractable text. Searches for Audit Trail, Audit Record, event history, date/time history, record retrieval and pagination found no LCP message or record format for the Audit Trail screen.

Related documented messages are not an Audit Trail mapping:

| Message | Request / response in document | Why it is not established as Audit Trail |
|---|---|---|
| `0x2A` Get Transaction Record | Model-specific request/record; refer to the message definition in LCP printed p. 20. | Describes transaction records, which the task explicitly says not to confuse with Audit Trail. No evidence connects it to the screen’s audit events. |
| `0x2C` / `0x2D` ticket lines | Empty request except message ID; response Return Code plus ASCIIZ ticket line (LCP p. 21). | Ticket text retrieval, not audit history. |
| `0x20` / `0x40` field reads | Request field number; response `rc`, `devStatus`, variable-width field data (LCP pp. 16, 21). | No audit record, event, index/count, or pagination fields are defined for these messages. |
| `0x7A` LCR.iQ field parameters | Request `msgID`, `param`, `block`; response `rc`, `devStatus`, metadata bytes (LCP p. 23). | Describes field metadata, not audit entries. |

The Product Manual describes access control to Audit Trails in Security settings (printed p. 136), but does not define an LCP retrieval protocol or the visible event-row schema in the material located. The Diagnostics message/data logs are separate UI/log features and are not evidence of Audit Trail equivalence.

## Mapping table

| Screen/API property | Message/Field | Encoding / pagination | Status |
|---|---|---|---|
| Record date | Unknown | Unknown | UNKNOWN |
| Record time | Unknown | Unknown | UNKNOWN |
| Event label/code | Unknown | Unknown | UNKNOWN |
| `value_1` | Unknown | Unknown | UNKNOWN |
| `value_2` | Unknown | Unknown | UNKNOWN |
| Record count / newest-oldest ordering | Unknown | Unknown | UNKNOWN |
| Pagination / next-record request | Unknown | Unknown | UNKNOWN |

No Audit Trail API can be implemented from this evidence without inventing a message or treating Transaction History as Audit Trail. Required evidence: an LCP/SDK message definition for audit records, or an official protocol supplement specifying record retrieval and pagination. Do not issue experimental messages to the device.
