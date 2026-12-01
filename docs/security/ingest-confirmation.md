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
Queue integration and actual browser/host acceptance are separate work; this
endpoint does not enable activity collection or establish LAN device access.
