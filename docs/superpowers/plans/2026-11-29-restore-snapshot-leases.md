# Restore Snapshot Leases Implementation Plan

> **For agentic workers:** Execute sequentially using synthetic data.

**Goal:** Reconcile deletions even when a backup captured a running job, without changing the active database.

**Architecture:** Validate and retire leases only in the private in-memory restore snapshot before applying the authenticated journal. Preserve attempts and retry eligible jobs with new tokens. Invalid lease records or journal failures prevent publication.

**Tech Stack:** Python 3.12, SQLite, Windows DPAPI, unittest.

### Task 1: Snapshot lease isolation

**Files:** `src/personalcontext/storage/restore_journal.py`, `src/personalcontext/storage/snapshot_leases/retire.py`, `tests/test_restore_snapshot_leases.py`, `docs/CONTRACTS.md`.

- [x] Create a protected synthetic backup with one marked and one allowed running event; verify restore removes the marked event, retires both old tokens, and preserves the live source and backup bytes.
- [x] Add malformed lease and on-disk connection rejection checks; run tests before implementation and observe failure.
- [x] Reset validated running leases to pending in memory before journal reconciliation, preserving attempts and rejecting malformed states.
- [x] Run restore, scheduler and deletion checks, lint and type checks; document unchanged expiry and derived-data limitations.
