# Multiple Source Consent Implementation Plan

**Goal:** Let the owner explicitly prepare paused consent for multiple registered sources in one policy update.

**Architecture:** Keep the existing owner-authenticated versioned policy API. The frontend collects explicit source/scope choices, rechecks all selected source identities and revocations, and submits one paused policy preserving denies.

**Tech Stack:** React, TypeScript, FastAPI, existing synthetic tests.

### Implementation and verification

- [x] Add failing transport tests for multiple sources, duplicates, denied/revoked sources and policy limits.
- [x] Extend the consent form and API to show and submit explicit choices while remaining paused.
- [x] Run frontend and synthetic HTTP checks, verify the form in a browser if available, and document remaining acceptance.
- [x] Update PC-002 PR; integrate the branch into the dependent PC-003 branch.
