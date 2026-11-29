# Quiesce Jobs Implementation Plan

> **For agentic workers:** Execute inline with synthetic tests and native validation.

**Goal:** Stop cooperative event-processing work before an internal deletion.

**Architecture:** Scheduler stops claiming new jobs, cancels the active coroutine and returns its exact lease to pending without consuming a retry. A bounded quiescence failure blocks deletion. Owner authorization is checked before pausing and rechecked by the existing writer operation.

**Tech Stack:** Python 3.12, asyncio, SQLite, unittest.

---

### Task 1: Scheduler quiescence

**Files:** `src/personalcontext/jobs/scheduler.py`, `src/personalcontext/jobs/repository.py`, `tests/test_scheduler_quiesce.py`.

- [x] Test a cooperative handler and a handler that delays cancellation; verify the exact lease becomes pending only after the handler ends.
- [x] Stop claiming, cancel the active handler, release its matching lease without consuming a retry, and report failure if it cannot finish within the bound.
- [x] Run `python -m unittest discover -s tests -p 'test_scheduler*.py' -q` and `python -m unittest discover -s tests -p 'test_*job*.py' -q`.

### Task 2: Authorized internal deletion

**Files:** `src/personalcontext/ingest/deletion/quiesced.py`, `tests/test_deletion_quiesced.py`, `docs/security/pc-003-single-delete.md`.

- [x] Verify a read-only owner snapshot before pausing; reauthorize on the writer after scheduler quiescence.
- [x] Test valid deletion after cooperative cancellation, invalid CSRF, and timeout without a marker; use an isolated synthetic database.
- [x] Document that detached tasks and threads are not proven stopped and that the user-facing API remains disabled; run deletion, restore, Ruff and MyPy checks.
- [ ] Run the full suite, update issue and PR, and verify CI for the final commit.
