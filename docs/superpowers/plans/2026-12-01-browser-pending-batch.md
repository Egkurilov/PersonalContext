# PC-007 Pending Batch Reconstruction Plan

**Goal:** Preserve the identity of the exact unresolved batch without storing a second copy of event content.

**Architecture:** A delivery claim stores up to 100 ordered event IDs, random insertion generations and SHA-256 payload fingerprints with unknown, unconfirmed or conflict states. A guarded IndexedDB read reconstructs them only if every current, unexpired record still matches; new, deleted, modified or replaced rows cannot be substituted. Hashes are calculated outside IndexedDB transactions and the rows, epoch and claim are rechecked in a final transaction. Partial responses update the unresolved references in the same transaction as acknowledgement. Revocation clears all references while retaining the blocking marker. Hashes of guessable payloads can themselves reveal information and are not encryption.

**Tech stack:** TypeScript, IndexedDB, Node and development-only fake-indexeddb.

1. Add `frontend/tests/browser-queue-pending.test.mjs`: reconstruct after reopening, exclude new records, retain only unresolved results, and reject replaced or revoked rows. Run the tests and verify the missing-module failure before implementation.
2. Add `extensions/browser/core/queue/refs.ts` and `pending.ts`; revise `claim.ts`, `ack.ts`, `storage.ts` and `gate.ts` to persist and validate a versioned bounded reference list. The prototype metadata version changes and older draft profiles fail closed; no released extension is migrated.
3. Run all frontend tests and strict TypeScript for `pending.ts` and `delivery.ts`; add the pending type check to CI. Do not start a network retry: reading a pending batch is not evidence that an earlier sender has stopped or that consent remains valid. Browser restart, safe retry coordination, trusted policy and MV3 integration remain open.
