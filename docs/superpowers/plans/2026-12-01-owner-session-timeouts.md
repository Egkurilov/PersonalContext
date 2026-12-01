# PC-002 owner session request deadlines

FR-13 / owner access: login, logout and session status must not leave the UI
indefinitely busy. A deadline or unexpected response is unknown, not proof of
login or logout. An accepted login is shown as signed in only after `/auth/me`
confirms the cookie. Password input is cleared immediately; no secret is logged.

1. Tests first: exact status/role, denied and rate-limited login, delayed login,
   delayed CSRF, lost logout response and no overlapping owner mutations.
2. Add bounded transport in `frontend/src/ownerAccessApi.ts`; use existing
   privacy deadline helper, same-origin cookies and fresh CSRF for logout.
3. Update `OwnerAccess` with explicit checking, signed-out and unknown states;
   hide privileged panels until owner status is confirmed. Guard stale updates.
4. Run frontend tests/build, verify a synthetic browser flow if the environment
   permits and document the active-time timeout and server-completion limits.
