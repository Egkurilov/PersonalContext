# PC-003 confirmed single-event deletion

FR-07 / privacy deletion: owner may explicitly confirm the current count
snapshot for a single event or its content. A validated same-origin, session and
CSRF request carries exact scope/counts and `confirm: true`; stale counts or
an absent target must not start deletion. The API does not claim whole-profile
or external-copy cleanup. A response lost after admission is unconfirmed.

1. Tests first: owner-confirmed event/content removal with synthetic journal,
   marker/audit verification, rejection of stale counts and invalid permission,
   duplicate/concurrent calls, and cancellation without overlapping operations.
2. Link scope/counts to protected single-event deletion; check the content count
   inside both writer transactions before appending the durable marker.
3. Add a bounded one-flight HTTP operation that survives request cancellation;
   independently reauthorize inside the protected operation and fail closed.
4. Verify focused Windows tests, existing lifecycle tests, Ruff, MyPy and staged
   scan. Document unclear outcomes, rollback and remaining UI/acceptance gaps.
