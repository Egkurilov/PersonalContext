# PC-007 Browser Queue Storage Plan

**Goal:** Implement a transactional IndexedDB storage primitive for a future, independently privacy-verified browser adapter.

**Architecture:** A dedicated database stores immutable metadata envelopes by event ID. Read/write transactions serialize duplicate detection, retention and oldest-first quota eviction; only transaction completion signals success. This is dormant storage and cannot verify privacy or capture consent. It must not be registered until an adapter validates metadata before persistence.

**Tech stack:** TypeScript, IndexedDB, Node tests with Apache-2.0 `fake-indexeddb` as a development-only in-memory test double.

1. Write tests in `frontend/tests/browser-queue-storage.test.mjs`: close/reopen preservation, idempotent retry, conflicting identity, seven-day expiry, oldest-first overflow with count, invalid input and backwards clock. Use only synthetic fixtures.
2. Verify the tests fail before `extensions/browser/core/queue/storage.ts` and `storageDb.ts` exist. Implement IndexedDB open/version change and transaction primitives, an enqueue operation capped at 100 MiB of UTF-8 serialized record data and seven-day age, and a read returning at most 100 records. IndexedDB metadata and index overhead are outside that size accounting. Store no token and perform no network or browser collection.
3. Execute `node --test frontend/tests/browser-queue-storage.test.mjs`, then strict type-check both modules and run `npm test --prefix frontend`. Document that the test double is not disk persistence or Chrome/Edge acceptance.
4. Review the diff, tests, lockfile, license and CI. Expiry runs only on queue access and requires the future scheduler. A system clock jump forward can prematurely expire data; no trusted clock exists. Queue response reconciliation, safe deletion, encryption of content, security validation, actual browser restart and end-to-end privacy controls must remain open until implemented and verified. Do not connect this generic storage primitive to a real collector until an adapter validates scope, consent and payload before persistence.
