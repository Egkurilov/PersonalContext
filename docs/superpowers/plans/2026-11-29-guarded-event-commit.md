# Guarded Event Commit Implementation Plan

> **For agentic workers:** Execute each checkbox in order; tests use synthetic data only.

**Goal:** Reject a late background event write when its lease, consent, retention or deletion state is no longer valid.

**Architecture:** Hold the authenticated deletion journal lock around an immediate writer transaction. Validate the event, lease, current policy and filters before and after the trusted internal callback, and roll back on invalidation. No collector, HTTP ingress or production handler is enabled.

**Tech Stack:** Python 3.12, SQLite, asyncio, unittest, Windows DPAPI.

### Task 1: Journal identity and transactional guard

**Files:** `src/personalcontext/ingest/deletion/gate.py`, `src/personalcontext/jobs/event_guard/commit.py`, `src/personalcontext/jobs/event_guard/policy.py`, `tests/test_guarded_event_commit.py`.

- [x] Create synthetic Windows tests proving an active lease can commit, while expiry, changed consent, pause, revoked source/device and deletion markers reject or roll back the callback.
- [x] Run `python -m unittest discover -s tests -p test_guarded_event_commit.py`; expect an import failure until the entry point exists.
- [x] Implement identity marker checks and current-policy validation inside `submit_capture`, requiring the bound journal and checking the same rows twice.
- [x] Run the test above and deletion, scheduler, lint and type checks; expect success.
- [x] Document that trusted job handlers must adopt the gateway, and that it does not stop detached side effects or activate collection.
