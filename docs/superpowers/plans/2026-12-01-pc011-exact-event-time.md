# PC-011 Exact Event Time Implementation Plan

> **For agentic workers:** Use synthetic events and preserve authorization boundaries; do not connect collection or the timeline API.

**Goal:** Convert existing validated event models into evidence slices without inventing unknown duration or losing timestamp precision.

**Architecture:** Keep timestamps as bounded exact decimal fractions of milliseconds, including dates before the Unix epoch. An internal adapter returns a tagged non-interval outcome for point, absent, zero or temporally inconsistent events; explicit intervals retain event identity, quality and policy version. Imported quality is preserved and mixed with other qualities without claiming it was measured. Callers must still enforce privacy, expiry, consent and deletion.

**Tech Stack:** Python 3.12, `fractions.Fraction`, Pydantic, unittest.

### Task 1: Exact UTC intervals and existing models

**Files:** `src/personalcontext/timeline/intervals/time.py`, `model.py`, `ranges.py`; `src/personalcontext/timeline/segments/model.py`, `sweep.py`; `src/personalcontext/timeline/conversion/event.py`; timeline and benchmark tests/scripts.

- [x] Write failing tests for fractional overlaps, pre-epoch values, exact timestamp limits, quality preservation and non-interval outcomes.
- [x] Extend the interval stages to bounded exact decimal milliseconds and preserve imported/mixed quality.
- [x] Convert validated existing event models, requiring an explicit positive duration and observation not before the end.
- [x] Require explicit measured quality for measured aggregates; test fractional benchmark inputs with verified totals.
- [x] Run targeted tests, native lint/type checks and full suite; document limitations and avoid claiming API or device acceptance.
