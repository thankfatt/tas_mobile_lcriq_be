# API Readiness Report

## Status

**Integration-ready for controlled local/mock-based client development; NOT production-ready for network exposure or hardware-certified operation.** No hardware access occurred in this audit. Classifications: route structure and settings CODE_VERIFIED; automated results MOCK_TESTED; LCP field/message evidence DOCUMENTED in referenced mapping docs; physical behavior NOT DEVICE_VERIFIED.

## Audit findings and implemented changes

- Inventory contains the 35 public OpenAPI paths plus hidden compatibility aliases: `API_INVENTORY.md`.
- Existing responses are not uniform: legacy reads return diagnostics/top-level properties, versioned reads use `success/data/meta`, command results have command-specific bodies. To protect Java/Flutter compatibility, success bodies were not renamed or wrapped.
- `_error()` now adds `meta.data_quality="ERROR"` and `meta.session_closed=true` while preserving existing error keys/status codes. This is additive.
- Readiness docs for Java, Flutter, endpoint contracts, timeout/error semantics, and limitations added/updated.
- Config retains 3s TCP connect, 2s per LCP read, 10s process-local device lock wait, localhost bind, explicit CORS origins, and transaction read disabled by default.
- No API authentication/authorization exists. Keep bind on localhost or put behind a reviewed authenticated private-network gateway before broader access. CORS is browser policy, not authentication.
- Runtime serializes sessions inside one process and closes in `finally`; multiple workers/processes do not share the lock. Deploy one worker per physical device unless an interprocess lock is designed.
- Composite request total duration can exceed one LCP read timeout. No automatic retries are added.
- OpenAPI advertises routes but most route response bodies remain generic/incompletely schema-typed; snapshot has a response model. Per-route error response models/examples are a remaining improvement.

## API contract compatibility

Success response shapes remain as implemented. Error envelope retains `success:false` and `error.code/message`, with additive `meta`. Unavailable/UNKNOWN field values must not be coerced to zero. Decimal measurements are often stringified for precision. See `API_CONTRACT.md` and `API_INVENTORY.md` for route-specific shapes and documented HTTP status codes.

## Security and deployment blockers

1. Authentication/authorization is absent, including for state-changing routes; do not expose the API on an untrusted network.
2. Device behavior, field support, and timing are not established by mock tests; physical hardware acceptance remains separate.
3. Transaction `0x2A` buffer effects and RC 125 meaning remain UNKNOWN; transaction feature gate must stay false until safe verification.
4. Java/Flutter base URL must be reachable from the client runtime; loopback only works on the same host/network namespace.

## Verification record

Import/OpenAPI passed (`35` paths; transaction route present; feature flag default false). `python -m pytest tests/unit -q` and `python -m pytest -q` each reported **107 passed**. `python -m compileall -q api services lcp tests` passed. No device request was made. Hardware status: NOT DEVICE VERIFIED.

Local Uvicorn startup/HTTP smoke test was attempted on `127.0.0.1:5011` without calling a device endpoint. The environment denied socket access with `An attempt was made to access a socket in a way forbidden by its access permissions`, so HTTP startup/health is NOT VERIFIED from this execution environment. No listener was left running.
