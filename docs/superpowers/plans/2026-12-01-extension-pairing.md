# PC-007 Local Extension Pairing Implementation Plan

**Goal:** Provide an owner-initiated Chrome/Edge extension pairing and connectivity check without registering activity capture.

**Architecture:** A Manifest V3 popup accepts a short-lived owner-issued pairing code and invokes a trusted service worker. The worker alone calls the fixed loopback API, validates bounded responses and keeps the device credential in trusted-context session storage. The UI receives only coarse status, never the device token. Browser restart clears the credential; this initial pairing path does not implement persistent credentials, collection, policy refresh, delivery, remote access or MV3 lifecycle acceptance.

**Tech stack:** Chrome MV3, native ES modules, existing local HTTP pairing contract, Node tests and a synthetic browser test.

1. Add tests for one-time enrollment, heartbeat, denied/invalid responses, fixed loopback destination, session storage failure, and sender isolation. Use synthetic values only.
2. Implement a loopback-only worker and a popup with explicit user actions. Require storage access restricted to trusted contexts; reject malformed responses and never return credentials to the popup. Do not request tab, history, private-mode or content permissions.
3. Verify with Node tests, manifest inspection and synthetic installed Edge pairing against a temporary local test server/profile where feasible. Report any browser-dependent check not performed.
4. Update PC-007 PR and issue with exact scope, temporary session credential behavior, tests, privacy, rollback and remaining acceptance gates. Do not enable collection.
