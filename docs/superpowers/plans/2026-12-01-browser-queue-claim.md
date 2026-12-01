# PC-007 Durable Delivery Claim Plan

**Goal:** Prevent a second local queue sender from starting while an earlier attempt may still have committed or be running.

**Architecture:** Before network dispatch, a read/write IndexedDB transaction validates the exact selected rows, checks the active epoch and writes a random durable claim. A full confirmed/permanent response clears that claim in the same transaction that applies acknowledgements. Unknown delivery, conflict, `not_committed`, a crash, or loss of the request leaves the claim in place across reopen and across connections; revocation clears queued rows but preserves the unresolved claim. `releaseUnsent` is for the trusted caller only when the transport proves it did not send. No automatic recovery after unknown delivery is introduced.

**Tech stack:** TypeScript, IndexedDB, Node and development-only fake-indexeddb.

1. In `frontend/tests/browser-queue-claim.test.mjs`, test reopening with an existing claim, simultaneous claims, and revocation while unresolved; tests fail until the claim module exists. Add stale-snapshot and response-application tests as integration work.
2. Extend queue metadata with a required versioned delivery marker. New profiles start with no claim; older prototype metadata fails closed. Preserve a valid marker during revocation, and use a blocking sentinel if it is corrupt. Keep revocation's logical clear independent of the wall clock.
3. Implement `claimDelivery` and `releaseUnsent` in `extensions/browser/core/queue/claim.ts`, and a shared exact-batch verification in `match.ts`. Integrate claims into `delivery.ts` and `ack.ts`; never clear a claim merely on timeout or a malformed result.
4. Run queue tests, all frontend tests and strict TypeScript for `delivery.ts`. Verify in a synthetic browser that a claim blocks a second connection after database reopening. Clearly record that reopening a database in one browser session is not an MV3 worker restart and that recovery, real consent, trusted sender and LAN acceptance remain open.
