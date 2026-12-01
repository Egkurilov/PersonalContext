# PC-007 Browser Queue Acknowledgement Plan

**Goal:** Apply a complete server result atomically to the exact sent queue snapshot without treating uncertain delivery as success.

**Architecture:** Each insertion receives a random immutable generation ID. A single IndexedDB transaction validates each snapshot item against the current row, then removes only confirmed and permanent-rejected items and counts permanent rejections. An absent, changed, duplicated or replaced row aborts the whole operation. Unconfirmed and conflicting rows remain queued; no network or collector is started.

**Tech stack:** TypeScript, IndexedDB, development-only `fake-indexeddb` and Node tests.

1. Add synthetic tests in `frontend/tests/browser-queue-ack.test.mjs` for mixed outcomes, malformed response, stale snapshot, duplicate snapshot IDs and an evicted/reinserted identity with the same timestamp and payload.
2. Verify tests fail before `extensions/browser/core/queue/ack.ts` exists. Extend the internal queue row with a `crypto.randomUUID()` generation, retain it on duplicate enqueue, and include it in size accounting and snapshots. No released browser queue uses the earlier row shape; it must fail closed rather than silently migrate unknown data.
3. Implement `applyOutcome` using the existing full-batch result classifier and one read/write transaction. Validate 1–100 distinct snapshot IDs and every current row before deleting, count permanent rejections, leave unconfirmed/conflicts in place and expose counts only after transaction commit. Missing or malformed data aborts with a generic error.
4. Run `node --test frontend/tests/browser-queue-ack.test.mjs frontend/tests/browser-queue-storage.test.mjs`, strict TypeScript for `ack.ts`, and `npm test --prefix frontend`. Add the type check to CI. Explicitly record that deleting an IndexedDB row does not guarantee forensic erasure and that real browser restart, sender and privacy-gate integration remain unverified.
