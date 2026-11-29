# Paused Source Consent Implementation Plan

**Goal:** Let the owner prepare explicitly selected source consent while capture remains paused.

**Architecture:** Reuse owner-only source listing, versioned policy, Origin and CSRF. The UI replaces existing allow/grant entries with a single explicitly selected registered source and scopes, preserves deny rules, and always sends `paused: true`. Global pause and source status are not resumed; missing or unverified sources do not become collectors.

**Tech Stack:** Existing React, TypeScript, FastAPI and node:test/unittest; no new dependencies.

**Checks:** malformed source responses, revoked/denied selection, bounded policy, no CSRF, stale version, concurrent mutation, explicit replacement warning, paused policy after write and no events/jobs, synthetic data only.

- [x] Add failing frontend transport and synthetic server integration tests.
- [x] Implement source selection, explicit confirmation and paused-only policy submission.
- [x] Check browser interaction with synthetic profile, unit/integration tests, build, Ruff and MyPy. CI and remaining acceptance are tracked in the PR.
