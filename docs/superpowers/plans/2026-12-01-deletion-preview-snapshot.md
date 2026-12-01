# Deletion Preview Snapshot Implementation Plan

> **For agentic workers:** Execute these steps sequentially with synthetic data and native checks.

**Goal:** Reject deletion if the selected event or content changes after the owner preview.

**Architecture:** Compute a process-keyed, in-memory HMAC over the bounded SQLite event and content row values. Compare it between preview reads, token confirmation and both checks in the protected deletion operation. Preserve session, latch, clock, journal and scheduler checks; never emit the fingerprint or row values in responses or logs.

**Tech Stack:** Python 3.12, SQLite, FastAPI, unittest.

### Task 1: Snapshot guard

**Files:** `src/personalcontext/ingest/deletion/preview/fingerprint.py`, `snapshot.py`, `guarded.py`; `src/personalcontext/ingest/deletion/confirm/http.py`, `delete_one.py`, `content_delete.py`, `quiesced.py`, `content_quiesced.py`; deletion tests.

- [x] Add failing synthetic HTTP and race tests for event and content changes with unchanged identifiers, counts and expiry.
- [x] Add bounded, process-keyed row fingerprinting and bind it to preview/confirmation.
- [x] Recheck it in the final protected transaction for both deletion scopes, preserving existing internal callers.
- [x] Run deletion, retention, recovery and browser-client tests, full native checks and review; document residual races and limits. The scan-race test added after the full run started passed three separate runs.
