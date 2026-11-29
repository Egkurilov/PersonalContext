# Deletion Audit Implementation Plan

> **For agentic workers:** Execute the tests, implementation and validation inline in this session.

**Goal:** Audit owner deletion and interrupted deletion recovery without personal data.

**Architecture:** Revision 0019 adds two fixed audit categories. The guarded reconciliation transaction records the category with the event and outbox deletions; revision 0018 remains supported for restore and startup reconciliation.

**Tech Stack:** Python 3.12, SQLite, Alembic, Windows DPAPI, unittest.

---

### Task 1: Migration and compatibility

**Files:** create `src/personalcontext/migrations/versions/0019_deletion_audit.py`; modify `src/personalcontext/audit/record.py`, `src/personalcontext/storage/restore_security.py`, `src/personalcontext/storage/restore_journal.py`, and the revision guards in `src/personalcontext/ingest/deletion/`.

- [x] Add synthetic upgrade, downgrade and old-backup tests; run `python -m unittest discover -s tests -p 'test_deletion_audit*.py' -q` and confirm the missing migration fails.
- [x] Rebuild `security_audit` with `event_delete` and `deletion_recovery`, preserving existing rows and refusing a downgrade that would discard either category.
- [x] Permit verified revisions 0018 and 0019 in reconciliation and restore, but require 0019 for newly issued owner deletion operations.
- [x] Update migration expectations and run the migration and restore test families.

### Task 2: Transaction and crash recovery

**Files:** modify `src/personalcontext/ingest/deletion/reconcile.py`, `src/personalcontext/ingest/deletion/delete_one.py`, and the single-delete tests.

- [x] Test that successful deletion records only category, actor, status, time and correlation ID in the same transaction; force audit failure and verify event and outbox roll back while the durable marker remains.
- [x] Record `event_delete` for an owner operation and `deletion_recovery` for startup reconciliation after a crash; do not add event IDs, keys, payloads or credentials to audit rows.
- [x] Run `python -m unittest discover -s tests -p 'test_deletion*.py' -q`, `python -m unittest discover -s tests -p 'test_restore*.py' -q`, Ruff and MyPy.
- [ ] Document the schema migration, downgrade restriction, old-backup behavior and remaining user-facing gates; push the branch and verify CI for the final commit.
