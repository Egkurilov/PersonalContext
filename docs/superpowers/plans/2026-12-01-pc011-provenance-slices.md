# PC-011 Provenance Slices Implementation Plan

> **For agentic workers:** Work on synthetic intervals only; this stage is not connected to collection or user-facing APIs.

**Goal:** Split overlapping interval evidence into deterministic per-device slices without losing identifiers, quality, blockers or separate playback.

**Architecture:** Validate explicit positive durations and canonical event IDs, deduplicate identical retries and reject conflicting identities. Sweep half-open boundaries per device and retain immutable evidence references and separate activity, attribution and blocker quality. Bounds prevent unbounded partitions; callers remain responsible for privacy, source trust, point events, durable storage and presentation.

**Tech Stack:** Python 3.12, standard library, unittest.

### Task 1: Evidence-preserving interval slices

**Files:** `src/personalcontext/timeline/segments/model.py`, `build.py`, `sweep.py`; `tests/test_timeline_provenance_slices.py`, `tests/test_timeline_provenance_reference.py`, `tests/test_benchmark_timeline_segments.py`; `scripts/benchmark_timeline_segments.py`.

- [x] Write failing tests for overlap, media, lock/idle, explicit quality, duplicate identity, malformed data and permutation stability.
- [x] Implement bounded deterministic slicing and preserve original event references without logging values.
- [x] Compare randomized measured slices with the independent interval-union aggregate and mixed-quality cases with a discrete reference.
- [x] Add a bounded synthetic partition benchmark with verified counts and no event data in its report.
- [x] Run native tests, lint, type checks, full suite and review; document bounds and missing PC-011 acceptance criteria. The benchmark test and final imported-quality case were added or strengthened after the full run started and passed separately.
