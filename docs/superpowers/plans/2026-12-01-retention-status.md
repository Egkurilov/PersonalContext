# Retention Status Implementation Plan

> **For agentic workers:** Execute inline in the current branch; use synthetic profiles only.

**Goal:** Give the authenticated owner an honest snapshot of whether automatic retention is configured or deferred by a running job.

**Architecture:** A single writer transaction authenticates the session and reads only journal binding and the existence of running jobs. A route checks the scheduler state and returns a bounded enum with no event identifiers. The consent panel displays the snapshot and explicitly states it does not prove cleanup completion.

**Tech Stack:** Python 3.12, SQLite, FastAPI, React, TypeScript, pytest, node:test.

---

### Task 1: Protected state

**Files:** Create `src/personalcontext/ingest/deletion/retention_status.py`; modify `src/personalcontext/jobs/ledger_token.py`, `src/personalcontext/api/routing/registry.py`; test `tests/test_retention_status_http.py`.

- [x] Add owner-session tests for unconfigured, configured, running-job deferral, missing session, malformed binding, stopped scheduler and no-cache; use synthetic data only.
- [x] Run `.venv\\Scripts\\python.exe -m pytest -q tests/test_retention_status_http.py`, expecting failure until the route exists.
- [x] Implement a writer operation that calls `session_active` in `BEGIN IMMEDIATE`, validates the binding generation and uses `SELECT 1 FROM jobs WHERE status='running' LIMIT 1`; return only `unconfigured`, `deferred` or `scheduled`.
- [x] Expose `GET /api/v1/privacy/retention/status`, reject query strings, require owner authentication and a live maintenance scheduler, and set `Cache-Control: no-store`. Add the writer operation to the restricted status authorizer allowlist, then test that trigger-mediated writes to jobs are denied.
- [x] Run `.venv\\Scripts\\python.exe -m pytest -q tests/test_retention_status_http.py tests/test_capacity_status_token.py` and fix failures.

### Task 2: Owner display

**Files:** Create `frontend/src/retentionStatusApi.ts`, `frontend/src/RetentionStatus.tsx`, `frontend/tests/retentionStatusApi.test.mjs`; modify `frontend/src/ConsentPanel.tsx` and `docs/CONTRACTS.md`.

- [x] Add frontend tests accepting only the three known enum values and rejecting extra fields, malformed values and failed HTTP responses.
- [x] Run `node --test frontend/tests/retentionStatusApi.test.mjs`, expecting failure until the client exists.
- [x] Implement a same-origin, no-store fetch and a manually refreshable display. Label results as a snapshot and say explicitly that completion and a deletion deadline are not confirmed.
- [x] Document that status does not authenticate journal contents, prove data deletion, or start a collector. Run `npm test --prefix frontend` and `npm run build --prefix frontend`.

### Task 3: Review and handoff

- [ ] Run focused retention and authorization tests, Ruff, MyPy and relevant frontend checks; record actual results and limitations in PR #38 and issue #3.
- [ ] Inspect `git status --short`, file line counts and `git diff --check`; stage only the planned files and commit with `git commit -m "Expose owner retention scheduling status"`.
- [ ] Push the existing `codex/pc-003-ingest-ledger` branch and inspect CI for the new head. Keep real collection disabled and do not claim the deferred second-device check.
