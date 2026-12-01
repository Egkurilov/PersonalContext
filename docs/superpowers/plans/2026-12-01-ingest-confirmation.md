# PC-003 / PC-007 Committed Ingest Confirmation Plan

**Goal:** Confirm exact already-committed synthetic browser batches after a lost response without resending or treating absence as proof that an old request stopped.

**Architecture:** Reuse the existing authenticated ingest prefilter, trusted classifier, current privacy checks, journal lock and transactional duplicate comparison. A bounded confirmation operation performs no event/job writes and returns only positive matches; every other per-item outcome is unknown. The dormant browser queue can acknowledge only confirmed immutable items and retains all unknowns. The default application has no production classifier or collector.

**Tech stack:** Python 3.12, FastAPI, SQLite single writer, TypeScript, IndexedDB, existing generated OpenAPI types.

### Guarded confirmation

**Files:** `src/personalcontext/ingest/ledger/record.py`, `src/personalcontext/ingest/browser/ledger/record.py`, `src/personalcontext/ingest/windows/record.py`, `src/personalcontext/ingest/windows/state_record.py`, `src/personalcontext/ingest/visit/`, `src/personalcontext/ingest/transport/`, nearest synthetic ingest tests, `schemas/`, `scripts/generate_ingest_openapi.py`.

1. Add failing synthetic tests for exact committed matches, missing or conflicting events, expired/revoked/denied records, tombstones, cross-device attempts, cancellation and no-write behavior.
2. Share the existing canonical sanitized digest and duplicate check; make confirmation explicitly non-inserting, including on malformed or missing rows.
3. Expose a separately documented, default-disabled, device-authenticated confirmation route with current journal, classifier, policy, source, filter, expiry and latch checks. Return only confirmed or unknown per item, never raw values.
4. Generate the contract and client types; verify schema, server, privacy negative cases and Windows synthetic integration. No physical device or real activity is required.

### Dormant queue integration

**Files:** `extensions/browser/core/queue/` and nearest synthetic queue tests.

1. Reopen a queue with a previously dispatched unknown batch; check that exact confirmed items are removed and every absent, expired, conflicting or denied item remains blocked.
2. Guard confirmation and acknowledgement with the existing epoch, immutable hashes and durable claim; reject late responses after revoke or replacement.
3. Verify concurrent confirmations, delayed old sends, partial confirmation and restart on synthetic data. Never infer that a missing record is safe to resend.
4. Document that an unknown result may remain blocked; full automatic offline retry and real browser/host acceptance remain open. No collector is registered or enabled.
5. In a disposable Edge extension and profile, test unknown delivery across a forced MV3 worker stop and a full browser restart using synthetic events and a simulated server. Check that the exact queued item survives and is removed only after positive confirmation. This is separate from the real-server loopback test.
6. Connect the disposable MV3 worker to an isolated local server with an origin-bound synthetic device, deliberate loss of a committed response, and an unknown event. Verify restart, confirmation, event/job counts and no replay without registering a real collector.
