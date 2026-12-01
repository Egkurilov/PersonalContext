# Synthetic HTTP Ingest Benchmark Implementation Plan

> **For agentic workers:** Execute inline with the repository's existing synthetic fixtures; do not enable real collectors.

**Goal:** Measure client response and ASGI request durations for guarded ingest over a local socket.

**Architecture:** A temporary profile has five synthetic devices and a bound journal. A test-only ASGI wrapper records only elapsed times and status codes. The benchmark checks acknowledgements and SQLite event/job counts, then releases the listener and temporary profile. It does not claim LAN, installed-app or release-gate coverage.

**Tech Stack:** Python 3.12, Uvicorn, httpx, SQLite, existing synthetic fixtures.

### Task 1: Prepare a synthetic profile

**Files:** Create `scripts/http_benchmark_setup.py`.

- [x] Use `IngestTransportEnabledTests` to create the owner, devices and protected journal; enroll three additional synthetic devices.
- [x] Create and unpause a browser source per device, allow only `example.org`, and grant metadata consent for the temporary profile.
- [x] Submit one synthetic seed event and use `guarded_benchmark_seed.seed_events` to populate the requested event count atomically.
- [x] Stop the fixture app before starting the socket app; retain the temporary directories until all processes and connections stop.

### Task 2: Measure and verify real loopback transport

**Files:** Create `scripts/http_benchmark_run.py` and `scripts/benchmark_http_ingest.py`.

- [x] Wrap only ASGI `/api/v1/ingest/batch` requests; record monotonic duration and HTTP status without storing payloads or credentials.
- [x] Start Uvicorn on an ephemeral loopback socket with the expected host and a synthetic classifier; authenticate the synthetic owner and resume only the temporary policy.
- [x] Send five concurrent batches of 100 distinct synthetic events per round. Require 200 and 100 accepted results per response.
- [x] Verify `events` and `jobs` counts in a separate SQLite connection. Report client and ASGI median, p95 and maximum with sample counts, plus in-process startup time.
- [x] Bound inputs to 1–900000 initial events and 1–20 rounds; stop the server before deleting the temporary profile. A stuck server remains an explicit failure.

### Task 3: Validate and document

**Files:** Create `tests/test_benchmark_http_ingest.py`; update `docs/CONTRACTS.md`.

- [x] Run a small subprocess smoke against a local socket and assert the sample count, data counts and absence of raw data in output.
- [x] Run `python -m pytest -q tests/test_benchmark_http_ingest.py`, Ruff and the normal relevant checks.
- [x] Run the benchmark with 900000 events and 10 rounds on Windows. Record hardware, metrics and the fact that loopback/injected classification is not the frozen or LAN release gate.
