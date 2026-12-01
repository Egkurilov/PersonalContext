# Deletion Journal Owner Setup Implementation Plan

**Goal:** Let an owner explicitly initialize the protected journal for an eligible new, empty profile while capture remains paused.

**Architecture:** Add a confirmation to the retention panel and call the existing owner/CSRF-protected journal endpoint. Treat failures after dispatch as unknown, refresh status and never initialize automatically.

**Tech Stack:** React, TypeScript, FastAPI, existing Windows synthetic profile tests.

### Work

- [x] Add failing frontend tests for fresh CSRF, successful 204 and rejected or uncertain outcomes.
- [x] Implement the confirmed action, clear status and bounded failure messages.
- [x] Run frontend and Windows integration checks, including a synthetic browser profile.
- [ ] Update documentation and PR with limitations and CI evidence.
