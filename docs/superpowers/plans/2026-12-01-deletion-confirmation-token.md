# Deletion Confirmation Token Implementation Plan

> **For agentic workers:** Execute these steps sequentially with synthetic data and native checks.

**Goal:** Bind a single-event deletion request to a recent owner preview.

**Architecture:** A bounded process-local registry issues opaque single-use tokens bound to the authenticated session, event, scope and preview snapshot. Confirmation consumes the token, then independently repeats existing session, journal, latch, expiry and count checks before deletion. Tokens expire monotonically and disappear on restart; lost responses remain unknown.

**Tech Stack:** Python 3.12, FastAPI, SQLite, React/TypeScript, unittest, Node tests.

### Task 1: Registry and transport

**Files:** `src/personalcontext/ingest/deletion/confirm/tokens.py`, `src/personalcontext/ingest/deletion/preview/http.py`, `src/personalcontext/ingest/deletion/confirm/http.py`, `src/personalcontext/app.py`, relevant deletion tests.

- [x] Write failing tests for binding, expiration, capacity, one use, and changed snapshots.
- [x] Implement bounded token issuance and consumption, retaining independent authorization and deletion rechecks.
- [x] Update existing synthetic HTTP tests; verify invalid or lost tokens cannot trigger deletion.

### Task 2: Browser contract and documentation

**Files:** `frontend/src/eventDeleteApi.ts`, `frontend/tests/eventDeleteApi.test.mjs`, `docs/CONTRACTS.md`, `docs/security/pc-003-single-delete.md`.

- [x] Update browser client and tests to require the opaque token; preserve one-shot and unknown-outcome behavior.
- [x] Document process-local limits and incomplete user selection/derived-data lifecycle.
- [x] Run targeted privacy tests, full native tests and frontend checks; record actual results in PR.
