# Capture Authorization Query Implementation Plan

> **For agentic workers:** Follow the steps sequentially with the native tests; no delegation is required.

**Goal:** Reduce duplicate source reads during capture authorization without changing privacy decisions.

**Architecture:** Validate the source identifier and device credentials as before, then use the existing source metadata lookup to establish source ownership. Keep every policy, clock, origin, latch, and commit recheck intact.

**Tech Stack:** Python 3.12, SQLite, unittest.

---

### Task 1: Preserve authorization boundaries

**Files:**
- Modify: `src/personalcontext/privacy/runtime/authorization.py`
- Test: `tests/test_device_capture_guard.py`

- [x] Add a synthetic test covering malformed, absent, and other-device source identities under an otherwise valid grant; verify no capture occurs.
- [x] Run the test and existing guard tests against the baseline.
- [x] Replace the duplicate source existence lookup with the existing metadata lookup, retaining identifier and bearer validation.
- [x] Run guard, transport, race, and ledger tests; run native lint and type checks.
- [x] Compare repeated synthetic benchmarks. Baseline ASGI p95: 345.0, 351.4, 350.9 ms; candidate: 339.0, 342.1, 355.2 ms. Each has 25 samples on a 10k-event temporary database; the overlapping results do not establish an end-to-end speedup. Run full suite and review before handoff.
