# Ambiguous IP Hostnames Implementation Plan

**Goal:** Prevent browser-interpreted numeric IP forms from being accepted as owner-approved DNS domains.

**Architecture:** Preserve explicit standard IP normalization but reject nonstandard domain input whose IDNA-normalized final label is numeric or hexadecimal, matching the browser's ambiguous IPv4 interpretation conservatively. The existing sanitizer continues to reject explicit IPs and unknown/private classifications; no collection is enabled.

**Tech Stack:** Python 3.12, standard URL and IDNA handling, unittest, synthetic fixtures.

### Task 1: Reject ambiguous numeric hosts

**Files:** `src/personalcontext/privacy/url_normalize.py`, `tests/test_url_ambiguous_ip.py`, `tests/fixtures/sanitizer-web.json`, `docs/security/pc-002-sanitizer.md`.

- [x] Reproduce browser-recognized hexadecimal, shortened, trailing-dot and Unicode-normalized IPv4 forms; show baseline failure and test that ordinary domains and canonical IP normalization retain their contracts.
- [x] Reject ambiguous DNS-like numeric hosts after IDNA normalization and verify sanitizer, owner filter validation and preview deny them without echoing inputs.
- [x] Preserve owner-only recovery of previously saved ambiguous rules while rejecting data preparation; other corrupt rules remain unavailable.
- [x] Run URL, sanitizer and filter tests, Ruff and MyPy; include limitations and synthetic evidence in the PR.
