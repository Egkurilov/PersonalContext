# PC-007 Browser Queue Revocation Plan

**Goal:** Atomically close and logically clear the local queue on revocation, invalidating stale in-flight local operations.

**Architecture:** The queue starts with no epoch; an internal caller may open an epoch only after it has independently checked real owner consent and policy. The caller supplies the observed revocation revision; authorization started against an older revision fails. Each enqueue, snapshot and acknowledgement rechecks the epoch under the same IndexedDB write transaction. Revocation clears entries, advances the revision and sets the epoch to null in one transaction, without relying on a working clock. A fresh epoch is required after revocation. This is a local race guard, not a consent system or cancellation of network requests; a caller that reads a fresh revision while relying on stale consent can still incorrectly reopen it.

**Tech stack:** TypeScript, IndexedDB, Node and development-only fake-indexeddb.

1. In `frontend/tests/browser-queue-revoke.test.mjs`, verify default closed state, revoke/clear across reopening, stale epoch rejection before reading an input, backwards-clock revocation, and concurrent enqueue versus revoke. The tests must initially fail because `gate.ts` does not exist.
2. Extend `storage.ts` metadata with a nullable random epoch, enforce it transactionally for enqueue and snapshot, and require it in `ack.ts` before inspecting the sent batch or applying a response. Existing prototype metadata lacking an epoch starts closed. Update existing synthetic tests to explicitly open a test epoch.
3. Implement `authorizeQueue` and `revokeQueue` in `gate.ts`. Revocation must clear items and invalidate the epoch atomically even if time is invalid; preserve a valid clock watermark and fail closed on a malformed one. The caller must independently verify consent before opening an epoch.
4. Run `npm test --prefix frontend` and strict TypeScript for `gate.ts` and `ack.ts`; add the gate type check to CI. Browser restart, network cancellation, physical erasure, privacy validation and extension integration remain unverified.
