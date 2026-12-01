# Retention Clock Guard Implementation Plan

**Goal:** Reject observed wall-clock rollback before a retention pass, including across database reopen, without enabling background collection or scheduling.

**Architecture:** Persist a dedicated high-water mark in `app_metadata` using the existing single writer and an immediate SQLite transaction. Commit the observation before any expiry journal or ledger operation. Reject invalid metadata and older time without logging inputs; leave capture paused on failure. This cannot detect changes between observations, clock jumps ahead or replacement/restoration of an older database.

**Tech Stack:** Python 3.12, SQLite, Windows tests with synthetic profiles.

### Task 1: Durable observed clock

**Files:** `src/personalcontext/ingest/deletion/retention_clock.py`, `src/personalcontext/ingest/deletion/expire_batch.py`, `tests/test_deletion_retention_clock.py`, `docs/CONTRACTS.md`.

- [x] Check valid repeated/increasing observations, rollback across reconnect, malformed persisted values and SQLite failure; ensure failure happens before marking or deleting synthetic events.
- [x] Persist the observation before a retention pass and reject older or malformed timestamps. Test a pass without expired events as well as expiry calls.
- [x] Run retention and clock tests, Ruff and MyPy, and document limits. Automatic retention remains disabled until scheduling, clock and handler coordination are complete.
