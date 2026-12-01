# Frozen Secret Canary Implementation Plan

> **For agentic workers:** Execute on a synthetic local profile and never print captured secrets.

**Goal:** Check actual credentials issued in the packaged PC-002 authentication and pairing smoke against diagnostics and audit output.

**Architecture:** Collect ephemeral synthetic bootstrap, password, session, CSRF, pairing, device and MCP secrets in memory. Capture output from both frozen processes in a temporary file, use a diagnostic positive control for each, and report only generic failures. No activity collector or remote device is needed.

**Tech Stack:** Python 3.12, Windows, PyInstaller, unittest.

### Task 1: Verify captured secrets

**Files:** `scripts/smoke_secret_canaries.py`, `scripts/smoke_frozen_auth.py`, `scripts/smoke_policy_restart.py`, `scripts/smoke_local_credentials.py`, `scripts/smoke_device_isolation.py`, `scripts/smoke_extension_pairing.py`, `scripts/smoke_mcp_scope.py`, `tests/test_frozen_secret_canaries.py`.

- [x] Add tests that missing controls, empty/short secrets, and secrets in either output cause generic failures without exposing values; verify a clean capture passes.
- [x] Run tests to observe missing helper; implement capture and verify both pre- and post-restart processes, plus audit.
- [x] Run the focused tests and the packaged smoke against a freshly built synthetic profile; run lint and type checks.
- [x] Document the tested paths and retain the manual native pairing and real LAN limitations.
