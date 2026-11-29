# Job Lease Delivery Implementation Plan

> **For agentic workers:** Execute the steps in order with synthetic data only.

**Goal:** Deliver the active lease to trusted guarded job handlers and reject stale completions.

**Architecture:** Preserve ordinary one-argument handlers. Explicit two-argument leased handlers return a boolean, so a rejected guarded commit is not acknowledged as success. Completion checks the token, attempt and unexpired lease in the writer transaction. Collection and normalization remain disabled.

**Tech Stack:** Python 3.12, SQLite, asyncio, unittest.

### Task 1: Completion fencing and handler dispatch

**Files:** `src/personalcontext/jobs/repository.py`, `src/personalcontext/jobs/scheduler.py`, `tests/test_job_leases.py`, `tests/test_scheduler_leased.py`, `tests/test_scheduler_guarded_event.py`, `docs/CONTRACTS.md`.

- [x] Add tests for lease expiry before completion and exact attempt matching; a reclaimed lease remains runnable.
- [x] Add tests that a leased handler receives the claimed token, success requires `True`, duplicate handler registrations are rejected, and old handlers still work.
- [x] Run the new tests to observe failure, implement conditional completion and leased dispatch, then rerun scheduler, lease and deletion tests.
- [x] Run native lint and type checks; document that guarded callbacks remain trusted and no real normalizer is enabled.
