# Phase 4.3 Transaction API Report

Route: `GET /api/v1/transactions/oldest`. Feature gate: `LCR_ENABLE_TRANSACTION_RECORD_READ`, default false. Disabled response is HTTP 503 before entering `device_session`; no TCP client is created. Enabled route calls `read_oldest_transaction_response()` once; that method sends one `0x2A`, parses a success record through the existing parser, and returns nonzero raw RC without assigning unsupported semantics. RC 125 is labeled `UNKNOWN / UNVERIFIED_DEVICE_RESPONSE_CODE`.

Session is request scoped and closed by the existing runtime context manager. The new route does not call ACK/delete (`0x2B`), clear, print, or delivery-control methods. No transaction ID selection, pagination, retries, or polling is provided.

Evidence: protocol layout DOCUMENTED in LCP Revision L p. 20; implementation CODE_VERIFIED. Buffer side effect and RC 125 meaning UNKNOWN. Physical-device compatibility NOT DEVICE VERIFIED. Do not enable the gate until device buffer behavior is verified safely.

## Verification

`tests/unit/test_transaction_read_api.py` covers disabled mode, zero sessions/commands while disabled, one `0x2A` on enabled success, decoded record, raw RC 125 and other nonzero RC, truncated response, transport exception cleanup, and no delete command. The service sends one request in a single call; no retry loop exists.

The pytest hang was traced by faulthandler to the existing `tests/unit/test_client.py` helper calling `socket.socketpair()`. On this Windows runtime, Python's fallback implementation blocked in `accept()` while trying to create the pair. The helper now uses an in-memory paired socket double, keeping client tests deterministic and avoiding OS TCP socket creation.

Results:

- `python -m pytest tests/unit/test_transaction_read_api.py -vv -s --tb=short`: 7 passed.
- `python -m pytest tests/unit/test_client.py -q`: 10 passed.
- `python -m pytest tests/unit -q`: 105 passed.
- `python -m pytest -q`: 105 passed.
- `python -m compileall -q api services lcp tests`: passed.

All tests use mocks/in-memory objects; physical-device behavior, including transaction-buffer effects, remains UNKNOWN and NOT DEVICE VERIFIED. The feature flag remains disabled by default.
