# Installer Watchdog Wait Bound Implementation Plan

> **For agentic workers:** Use only owned synthetic child processes; do not run an installer or uninstaller locally.

**Goal:** Preserve the watchdog deadline when stopping the child process fails.

**Architecture:** Avoid implicit unbounded `Popen.__exit__` waiting after cleanup failure. Continue using the existing tree termination helper and temporary output file; propagate failure and never claim surviving children stopped.

**Tech Stack:** Python 3.12, unittest, GitHub Actions Windows.

### Task 1: Bound cleanup failure

**Files:** `scripts/installer_watchdog.py`, `tests/test_installer_watchdog.py`.

- [x] Add a synthetic sleeping child test that makes the stop helper fail, requires prompt failure, and independently cleans up the owned child.
- [x] Run the test and confirm the existing implicit context-manager wait exceeds the bound.
- [x] Remove the unbounded implicit wait while retaining normal timeout, output, and failure semantics.
- [x] Run process-helper tests, lint and type checks; keep the existing installer acceptance workflow unchanged.
