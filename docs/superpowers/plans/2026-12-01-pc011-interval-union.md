# PC-011 Interval Union Implementation Plan

> **For agentic workers:** Execute these steps sequentially with synthetic data; later persistence and API integration remain separate work.

**Goal:** Compute deterministic measured activity and separate playback without double-counting overlapping windows or devices.

**Architecture:** A pure leaf accepts only validated positive UTC-millisecond intervals; it unions intervals by device, subtracts idle/lock, assigns browser precedence over applications, and unions activity across devices. Point visits, unknown durations, ingestion, privacy filtering, persistence, date grouping and the timeline API remain the responsibility of their respective stages and are not represented as measured time here.

**Tech Stack:** Python 3.12, standard library, unittest.

### Task 1: Validated union

**Files:** `src/personalcontext/timeline/intervals/model.py`, `ranges.py`, `summary.py`; `tests/test_timeline_interval_union.py`.

- [x] Write failing tests for PC-011 T01, cross-device overlap, idle/lock boundaries, malformed intervals, duplicates and input permutations.
- [x] Implement sorted union and subtraction and a deterministic per-device summary with separate media.
- [x] Compare synthetic randomized cases to an independent discrete-time reference, including boundaries and reorderings.
- [x] Add a bounded synthetic scale benchmark with a verified count oracle and a small contract test.
- [x] Run native tests, lint, type checks and full suite; document assumptions and remaining PC-011 dependencies. The final strict quality check and benchmark tests were added after the full run started and passed separately.
