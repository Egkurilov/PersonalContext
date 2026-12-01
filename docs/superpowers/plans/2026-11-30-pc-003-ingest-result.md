# PC-003 Ingest Result Implementation Plan

> **For agentic workers:** Execute the bounded tasks inline; use synthetic data only.

**Goal:** Publish the current bounded per-item ingest response contract and verify it against the HTTP route.

**Architecture:** Reuse one result literal in the ledger and response model. Generate a JSON Schema; exercise mixed outcomes through the existing synthetic-classifier HTTP fixture. This does not implement detailed rejection codes or enable a collector.

**Tech Stack:** Python 3.12, Pydantic, JSON Schema, unittest, FastAPI.

### Task 1: Contract and behavior

**Files:** `src/personalcontext/contracts/ingest_result.py`, `src/personalcontext/ingest/ledger/record.py`, `scripts/generate_schemas.py`, `schemas/ingest-result.v1.schema.json`, `tests/test_ingest_result_schema.py`, `tests/test_ingest_transport_enabled.py`, `docs/CONTRACTS.md`.

- [x] Test that the schema permits zero to 100 results from `accepted`, `duplicate`, `conflict`, and `rejected`, and rejects other shapes and extra fields.
- [x] Generate the schema from a Pydantic response model using the same literal as the ledger.
- [x] Test a synthetic HTTP batch producing all four outcomes in input order, then validate the actual response against the generated schema.
- [x] Document that rejection reason codes and full OpenAPI remain open.
- [x] Run schema and HTTP tests, batch regression, Ruff, MyPy, and inspect the diff before committing.
