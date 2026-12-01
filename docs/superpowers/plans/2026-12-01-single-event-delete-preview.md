# PC-003 single-event deletion preview

FR-07 / privacy deletion: expose an owner-only, read-only snapshot of the
current event, content and linked job counts for one canonical event UUID and
the requested `event` or `content` scope. The response has no event data or ID.
It is a point-in-time estimate, not authorization or confirmation to delete.
Other records, derived data, exported copies and backups are not counted.

1. Contract: POST `/api/v1/privacy/deletion-preview`, exact JSON keys
   `event_id` and `scope`, strict Origin, owner session and CSRF, no-store.
   Reject invalid input and unknown schema; zero counts for an absent event.
2. Tests first: synthetic event with and without content, scope-specific counts,
   missing owner, bad CSRF/origin/input, unknown tables, no mutation or pause.
3. Implement a bounded single-writer snapshot in `ingest/deletion/preview`,
   register its HTTP router, and preserve the existing protected deletion path.
4. Verify focused Windows tests, Ruff, MyPy, diff and staged security scan.
   Document limits; no deletion endpoint, UI or real collection is enabled.
