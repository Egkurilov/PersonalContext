# Retention Clock Forward-Jump Guard

**Goal:** Refuse expiry if observed wall time jumps ahead of a persisted monotonic reference; do not enable scheduled deletion.

**Architecture:** Persist wall and monotonic anchors alongside the existing high-water mark in the same SQLite transaction. Compare subsequent samples to the original anchors with a small rounding tolerance, including after database reopen. A missing half-anchor, invalid value, observed monotonic reset, rollback or excess forward movement fails closed before expiry markers or deletion.

**Tech Stack:** Python 3.12, SQLite, monotonic clock, existing single writer and unittest synthetic fixtures.

**Scope and limitations:** First observation establishes an unverified anchor. Reset/reboot, legacy upgrade after a long gap and sleep behavior may conservatively block expiry. This cannot prove elapsed time across replacement/restoration of the database or an undetected reboot, and does not implement the scheduler or full retention lifecycle.

- [x] Add a synthetic reproduction showing that a forward wall-clock jump currently deletes an unexpired event; cover reopen, drift accumulation and malformed or reset anchors.
- [x] Implement and integrate atomic anchor checking with the existing expiry clock; preserve rollback protection and do not change actual collection settings.
- [x] Run clock, expiry, replay and restoration tests, Ruff and MyPy. Document compatibility, limitations and rollback in PC-003; full suite and CI are tracked in the PR.
