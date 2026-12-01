# Authentication Path Variants Implementation Plan

**Goal:** Reject common authentication and registration path variants before any permitted web metadata can be returned or persisted.

**Architecture:** Extend the existing conservative normalized-path deny matcher, preserving its existing segment boundaries and decoding pipeline. Keep source collection disabled and reuse the same sanitizer in preview and guarded ingestion.

**Tech Stack:** Python 3.12, unittest, existing sanitizer and preview API.

### Task 1: Reject common auth routes

**Files:** `src/personalcontext/privacy/sanitizer/web.py`, `tests/test_sanitizer_auth_paths.py`, `docs/security/pc-002-sanitizer.md`.

- [x] Add synthetic cases for sign-in/sign-out/sign-up and log-in/log-out separator variants, OAuth2, authorization/authentication and registration, including case and encoded variants. Confirm ordinary unrelated paths remain available.
- [x] Run the new test against the baseline and verify previously accepted auth paths fail the assertion, then extend the matcher without altering input logging or privacy defaults.
- [x] Run sanitizer and preview tests, Ruff and MyPy. Document conservative false positives and remaining unrecognized auth routes.
