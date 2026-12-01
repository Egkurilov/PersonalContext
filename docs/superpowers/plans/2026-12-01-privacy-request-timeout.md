# PC-002 Privacy Request Timeout Implementation Plan

**Goal:** Bound owner pause, withdrawal, source consent and status requests without presenting an uncertain mutation as successful.

**Architecture:** A bounded per-operation helper races an abort signal against the complete request, including response parsing. It retains the admission slot until the underlying operation settles. Mutation callers check the signal after obtaining CSRF and before sending the write; already-sent writes remain unconfirmed after a timeout.

**Tech stack:** TypeScript, browser Fetch and AbortSignal, Node's built-in test runner.

### Owner privacy transport

**Files:** `frontend/src/privacyRequest.ts`, `frontend/src/privacyPauseApi.ts`, `frontend/src/consentApi.ts`, `frontend/src/sourceConsentApi.ts`, `frontend/src/deviceAccessApi.ts`, `frontend/tests/privacyRequest.test.mjs`, `frontend/tests/privacyRequestMutation.test.mjs`.

1. Add synthetic tests for stalled CSRF fetch and body, stalled mutation, stalled status and source reads, retained admission and successful retry after settlement.
2. Verify the tests fail with the existing unbounded transport.
3. Implement a 15-second deadline and abort-aware checks before each mutation, preserving existing HTTP contracts and conservative UI messages.
4. Run the new and existing privacy transport tests, frontend type/build checks, and inspect the diff for storage or collector changes.
5. Record that timeout is not proof of server-side cancellation and that real capture remains disabled.

### Device access transport

**Files:** `frontend/src/deviceAccessApi.ts`, `frontend/tests/deviceRequestTimeout.test.mjs`.

1. Reproduce stalled device-list and revoke requests, including delayed CSRF and a sent but unconfirmed revoke.
2. Bound standalone reads and revoke using the existing helper. A source-consent read keeps its caller's signal and does not contend with the standalone device panel.
3. Check that late CSRF cannot send revoke, an unsettled revoke blocks duplicates, and a settled operation allows a later retry; verify the UI reports an unknown result after timeout.
4. Run synthetic device and consent tests, frontend build and a browser timeout check. No real device is revoked.
