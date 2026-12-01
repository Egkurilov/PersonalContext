# PC-007 Unconfirmed Delivery Retry Plan

**Goal:** Retry only the exact, still-authorized subset explicitly returned as `not_committed`, without allowing concurrent retries or silently retrying an unknown outcome.

**Architecture:** Queue delivery uses one transport attempt per claim. A completed response to that one attempt can mark `not_committed` rows as `retryable`; older `unconfirmed` rows have no such provenance. A durable reference transitions atomically from `retryable` to `retrying` before invoking the loopback transport once. Only one transaction can perform this transition. A valid response applies to the exact fingerprinted rows and either clears or updates the claim; a crash, cancellation or transport error after dispatch leaves `retrying` blocked. `unknown`, legacy `unconfirmed`, `conflict` and `retrying` are never retried by this path. The caller must independently verify current policy, link cancellation to revocation, and call this path explicitly after configuration refresh.

**Tech stack:** TypeScript, IndexedDB, Node and development-only fake-indexeddb.

1. Add synthetic `frontend/tests/browser-queue-retry.test.mjs` coverage: partial `not_committed` then duplicate acknowledgement, fresh authorization, simultaneous retries, denial, conflict/unknown rejection and failure after dispatch surviving database reopen. Run the tests before implementation and verify the missing-module failure.
2. Extend `refs.ts` with validated `retryable` and `retrying` states. Add transactional `beginRetry` and known-unsent cancellation in `retryClaim.ts`: rehash outside the transaction, then recheck claim, rows, epoch, state and expiry inside it. The snapshot alone is not consent or proof of a prior request finishing.
3. Implement `resumeUnconfirmed` in `retry.ts` using the existing retrying transport, loopback-only target and `applyOutcome`. Keep per-context exclusion with the original sender. An exception after transport invocation retains the durable `retrying` state.
4. Run all frontend tests and strict TypeScript for `retry.ts`, and a synthetic same-host browser smoke. Record that automatic recovery from an unknown response, trusted extension policy, MV3 lifecycle, real server and LAN remain open; no real collector is registered.

5. When expiry or overflow removes an item, atomically forget its reference only if it is in `retryable` state. Keep unknown, in-flight, legacy and conflict markers blocked. If the last eligible reference is removed, release its completed claim; delivery still requires fresh policy and a new durable claim. Test full and partial expiry, overflow, unknown requests, and rollback of cleanup.
