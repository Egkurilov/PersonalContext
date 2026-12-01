# PC-007 Timed Browser Transition Plan

**Goal:** Connect the existing pure browser interval transition to UTC conversion while retaining fail-closed clock and eligibility handling.

**Architecture:** Each synthetic observation supplies a wall/monotonic sample. State carries the open interval, its starting sample and the latest sample. The transition closes only proven intervals, maps them with the UTC converter and resets on invalid, reversed or divergent clocks. Gap closure uses the previous sample; 15-minute splits use the preceding sample for the next segment. No browser APIs, collection, storage or delivery are registered.

**Tests:** Synthetic switches, untrusted/private observations, gap closure, clock discontinuity and 15-minute splits with exact durations and UTC timestamps. Check corrupted state and no duplicate duration.

**Validation:** Node tests for transition, converter and composition; strict TypeScript and CI. A trusted source, consent, real sleep behavior, timezone grouping and end-to-end capture remain open.
