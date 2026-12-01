# PC-007 Browser Loopback Delivery Plan

**Goal:** Reuse the guarded ingest client for an extension on the same host without permitting arbitrary destinations or starting collection.

**Architecture:** The existing client retains its same-origin default and accepts only a fixed extension-loopback target. The retry wrapper passes that target while preserving its existing cancellation, privacy rechecks and unknown-delivery behavior. Remote LAN HTTPS and a real MV3 caller remain separate requirements.

**Tech stack:** TypeScript, browser fetch, Node tests with synthetic responses.

1. In `frontend/tests/extension-ingest-target.test.mjs`, verify the fixed loopback URL, rejection of arbitrary targets before fetch, and retry authorization checks. Run the file before implementation and verify it fails.
2. Update `frontend/src/ingestClient.ts` and `frontend/src/ingestRetry.ts` so the target can be only omitted or `extension-loopback`; use the literal `http://127.0.0.1:17890/api/v1/ingest/batch` for the latter. Reject other values before sending and preserve the existing default URL and response checks.
3. Run all frontend tests and TypeScript/build checks. Validate that synthetic mock requests carry no real credentials or activity. Document that real extension CORS, host permission, consent, LAN HTTPS, cancellation across contexts and end-to-end queue delivery remain unverified.

4. Implement `extensions/browser/core/queue/delivery.ts` using the existing retrying transport, queue snapshot and atomic acknowledgement. Require a live abort signal and a caller-provided fresh authorization check before reading and before each send; do not activate the function anywhere. Bound each request to 100 events and 1 MiB, verify queued IDs and device IDs before dispatch, and keep rows on malformed payloads, errors, denied policy or unknown delivery. Serialize same-database attempts in the current JavaScript context; a cancelled unknown send blocks further attempts in that context rather than overlapping an unsettled request.
5. Add synthetic IndexedDB tests for successful per-item acknowledgement, denied policy, malformed metadata, unknown delivery, cancellation and repeated attempts. Verify exact loopback fetch and no accidental caller data in errors. Check the TypeScript module and include the tests in the existing frontend CI. Record that cross-context/worker coordination, durable block recovery, actual MV3 and LAN HTTPS are still open.
