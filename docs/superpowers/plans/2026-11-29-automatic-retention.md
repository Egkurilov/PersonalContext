# Automatic Retention Implementation Plan

**Goal:** Run bounded journal-backed expiry from the existing scheduler without starting capture.

**Architecture:** Scheduler calls a periodic coroutine while idle between jobs. The coroutine uses the existing single writer and deletion journal. A first clock observation only establishes an anchor; at least 60 monotonic seconds must pass before deletion. Unbound profiles are untouched, running jobs defer cleanup, and clock/journal failures pause capture and stop the scheduler. A successful deletion remains paused until a separate owner action. No new collector or network access is enabled.

**Tech Stack:** Python 3.12 asyncio, SQLite WAL, DPAPI-protected deletion journal, unittest synthetic fixtures.

**Files:** `src/personalcontext/jobs/maintenance.py`, `src/personalcontext/jobs/scheduler.py`, `src/personalcontext/ingest/deletion/automatic.py`, `src/personalcontext/ingest/deletion/retention_clock.py`, `src/personalcontext/app.py`, `tests/test_retention_automatic.py`, `tests/test_scheduler_maintenance.py`, `docs/CONTRACTS.md`.

- [x] Add failing tests for first observation, warmup, automatic expiry, active jobs, clock failure, periodic scheduling and stop.
- [x] Wire bounded expiry into the existing scheduler and app lifespan; keep failure and clock conditions fail closed.
- [ ] Run targeted synthetic tests, full Windows suite, Ruff, MyPy and both-platform CI; document migration, rollback, clock limits and remaining adapter acceptance.
