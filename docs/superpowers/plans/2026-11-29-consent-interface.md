# Owner Consent Interface Implementation Plan

**Goal:** Show existing owner policy and allow global consent withdrawal without enabling any collection.

**Architecture:** The authenticated React panel reads the existing owner-only policy API and sends a versioned paused policy with empty allow/grants while preserving deny rules. The existing server enforces session, Origin, CSRF, optimistic concurrency and the capture latch. New capture grants and source switches remain unavailable until the separate privacy and collector gates are met.

**Tech Stack:** Existing React, TypeScript, FastAPI and unittest/node:test; no new runtime dependency.

### Task 1: Owner consent and withdrawal

**Files:** `frontend/src/ConsentPanel.tsx`, `frontend/src/consentApi.ts`, `frontend/src/OwnerAccess.tsx`, `frontend/tests/consentApi.test.mjs`, `tests/test_consent_withdraw_http.py`, `docs/security/pc-002-consent-ui.md`.

- [x] Add synthetic API tests for validation, no-cache reads, fresh CSRF, preserving deny rules and failed/stale writes.
- [x] Verify server withdrawal requires owner and CSRF, removes grants, preserves deny rules, increments version and pauses; stale versions fail closed.
- [x] Implement the owner panel, state validation and explicit confirmation; show current grants and expiration without implying that data collection is enabled or that existing data is deleted.
- [x] Run frontend tests/build, backend consent/policy checks, Ruff and MyPy; document any unverified UI and real-device acceptance.
