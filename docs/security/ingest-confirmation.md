# Positive-only ingest confirmation

`POST /api/v1/ingest/confirm` accepts the same bounded batch and device credentials
as ingest, including the approved extension-origin binding. It requires the
trusted classifier, current permissions, source and privacy policy, expiry,
deletion journal and fail-closed guards. The default application does not
register a production classifier or start a collector.

For each supplied event, `confirmed: true` means the exact sanitized event was
already committed for that device and remains permitted. `false` means only
unknown: it includes missing, conflicting, deleted, expired and denied events.
It does not prove that an earlier request cannot still commit, and does not
authorize a resend. The confirmation transaction is read-only and does not add
events or jobs. Responses do not echo event content and are not cached.

The TypeScript client validates response shape and bounds, and does not retry.
The dormant queue removes only positively confirmed immutable entries after
rechecking authorization, epoch, claim, hashes and expiry. Unknown entries keep
their prior state; confirmation itself never makes an entry eligible for replay.
The queue and endpoint do not enable collection or establish LAN access.
Actual browser/host acceptance remains open.

A Windows synthetic test uses the real local HTTP server and a Node queue with
an in-memory IndexedDB substitute. It drops a completed batch response, then
confirms one committed event while retaining a rejected event as unknown. This
does not exercise MV3, persistent browser storage or a second device.
Separately, a disposable Edge extension uses the real queue and IndexedDB with
a test-only worker and simulated server. It verifies an unknown claim survives
a forced worker stop and a complete browser restart before confirmation. It
does not test the production worker, real server, or natural suspension.
Another isolated Edge test connects a test-only worker to the real loopback
server with an extension-origin-bound synthetic device and injected classifier.
After the committed response is discarded and the browser restarts, the queue
confirms one event and retains one unknown event; SQLite has exactly one event
and job. This does not register a collector or exercise the production worker.
