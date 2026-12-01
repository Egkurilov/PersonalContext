# Nested Entity Path Filtering Implementation Plan

> **For agentic workers:** Use synthetic paths and verify fail-closed behavior before persistence.

**Goal:** Reject URLs whose paths retain a further HTML entity decoding step after sanitizer normalization.

**Architecture:** Keep the existing percent decoding and text sanitizer. Reject residual recognized HTML entities before accepting the normalized path, preventing additional decoding from revealing a sensitive route or path separator.

**Tech Stack:** Python 3.12, unittest, FastAPI.

### Task 1: Reject ambiguous path encoding

**Files:** `src/personalcontext/privacy/sanitizer/web.py`, `src/personalcontext/privacy/sanitizer/text.py`, `tests/test_sanitizer.py`, `tests/test_sanitizer_path_normalization.py`, `tests/test_sanitizer_preview_http.py`.

- [x] Add synthetic nested-entity cases for sensitive paths, traversal and separators, plus a safe Unicode control.
- [x] Verify existing sanitizer accepts at least one unsafe case, then reject any remaining effective entity decoding after normalization.
- [x] Exercise the owner preview route without echoing the rejected input, run sanitizer and integration suites, and verify lint/types.
- [x] Document the conservative rejection and report that collector and ingest remain disabled.
