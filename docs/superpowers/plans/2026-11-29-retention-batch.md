# Protected Retention Batch Implementation Plan

**Goal:** Add a bounded internal expiry operation that durably marks expired synthetic events before removing their ledger rows and jobs.

**Architecture:** Execute on the existing single writer. Pause and drain capture, validate the current schema, journal binding, all candidate rows and absence of running jobs, then append each marker under the protected store lock and reconcile the ledger. An interrupted operation leaves capture paused; startup reconciliation consumes already durable markers. The operation is not scheduled until its lifecycle, clock and background-handler coordination are separately verified.

**Tech Stack:** Python 3.12, SQLite, Windows DPAPI journal, unittest.

### Task 1: Bounded expiry operation

**Files:** `src/personalcontext/ingest/deletion/expire_batch.py`, `tests/test_deletion_expire_batch.py`.

- [x] Prepare an isolated bound journal and synthetic committed events. Check expiration boundary, preservation of unexpired rows, markers, event/job deletion and replay suppression.
- [x] Verify running jobs and missing storage fail closed; injected failure after a durable marker blocks resume and reconciliation deletes the marked record.
- [x] Implement the single-writer operation with a maximum of 100 new markers and no event payload in return values or errors. Reconciliation can additionally remove any previously marked rows.
- [x] Run the targeted tests, lint and types; record that scheduling, wall-clock rollback protection and full retention lifecycle remain unfinished.
