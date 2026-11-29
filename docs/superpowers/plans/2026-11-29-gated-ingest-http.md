# Gated Ingest HTTP Implementation Plan

> **For agentic workers:** Use only synthetic data. Never enable collection in the shipped application.

**Goal:** Exercise the real bounded HTTP-to-ledger path while keeping production ingestion disabled until an independently trusted classifier is supplied.

**Architecture:** The application mounts a device-bearer route, but its trusted classifier is absent by default and cannot be set through HTTP. An explicitly supplied in-process classifier is responsible for independently establishing privacy classification, never trusting request claims. Authenticated bounded batches use the existing journal-bound writer, which rechecks authorization and policy before commit.

**Tech Stack:** Python 3.12, FastAPI, SQLite, Windows DPAPI, unittest.

### Task 1: Fail-closed transport and synthetic acceptance

**Files:** `src/personalcontext/ingest/transport/http.py`, `src/personalcontext/api/routing/registry.py`, `src/personalcontext/app.py`, `src/personalcontext/devices/extension_cors.py`, `tests/test_ingest_transport_http.py`, `tests/test_ingest_transport_enabled.py`, `docs/CONTRACTS.md`.

- [x] Verify the default application refuses ingestion without reading or persisting the submitted body.
- [x] On Windows, configure only a synthetic in-process classifier and protected journal; test default deny, wrong token/device, explicit consent, duplicate, revoke, oversized and malformed batches without input echoes.
- [x] Run tests to show the route is missing, then implement strict bearer and origin binding, bounded body, classifier gating and journal-guarded commit.
- [x] Run the full unit/contract suite, lint and types. Document that no production classifier or collector is installed, so real ingestion remains disabled.

Additional synthetic checks cover mixed-batch prefiltering, marked identities, pause/resume races, consent expiry, and process death after commit before the HTTP response. The classifier and collection remain unavailable in the shipped app.

### Task 2: Synthetic loopback socket acceptance

**Files:** `tests/test_ingest_loopback_socket.py`.

- [x] Start the application on an ephemeral loopback socket with an isolated synthetic database and an explicitly injected test-only classifier; keep the normal fixed Host/Origin policy.
- [x] Over the actual socket, verify denial before consent, device binding, sanitization before persistence, duplicate acknowledgement, revocation and durable event/job counts.
- [x] Run the targeted test, lint and types; record that this is local synthetic traffic, not a real collector, LAN peer, or full acceptance.

### Task 3: Consent denial over the socket

**Files:** `tests/test_ingest_loopback_socket.py`, `tests/support_ingest_socket_policy.py`.

- [x] On the same synthetic socket scenario, update owner policy so the source is both allowed and denied and confirm a fresh event is rejected without persistence.
- [x] Age the synthetic policy through the app's writer and confirm expiry returns a denial, pauses capture, and leaves the original event and job counts unchanged.
- [x] Run the socket and transport tests, Ruff and MyPy. Report the injected classifier and synthetic clock manipulation as test-only.
