# PC-002 threat model and security review

## Boundaries and assets

The owner controls one Windows user session and explicitly approves sources.
Owner passwords, session cookies, CSRF tokens, pairing codes, device tokens,
consent rules and any future activity are sensitive. Local processes and web
pages are not trusted merely because the app listens on loopback. Device tokens
are distinct from owner sessions; source identifiers alone are not credentials.
Database encryption at rest is not provided by SQLite or by DPAPI backup.

## Threats and current controls

| Threat | Control and evidence | Remaining boundary |
| --- | --- | --- |
| DNS rebinding, hostile LAN, forged proxy headers | Exact loopback bind and peer, scheme, Host and Origin checks; proxy header interpretation disabled and forwarding headers rejected; WebSocket upgrades are disabled and rejected at ASGI boundaries; `test_app.py`, `test_proxy_headers.py`, `test_websocket_boundary.py`, frozen smoke. | Private HTTPS is experimental, explicitly enabled and periodically monitors firewall snapshots; live LAN acceptance and firewall monitoring gaps remain. Do not expose it directly to the internet or add a reverse proxy. |
| Cross-site request and session theft | Origin and CSRF on owner mutations; HttpOnly, Strict cookies and Secure on HTTPS; no wildcard CORS; HTTP and same-host private TLS socket tests. Sessions observed outside their validity interval are revoked transactionally. | Same-user malware or a compromised owner browser can still act as the owner. Separate-device HTTPS acceptance and unobserved clock rollback remain unverified. |
| Guessing passwords or enrollment codes | Argon2id, bounded password executor, persistent attempt limits, one-time expiring high-entropy codes; hashes in SQLite; auth and device tests. | Global throttling permits temporary denial of service; access to the Windows user account remains a trust boundary. |
| Device impersonation or overprivilege | Hashed bearer bound to device and individual scopes; owner-authorized revoke; source bound to one device; device and source tests. | A stolen bearer acts within its scopes until revoked; no real ingestion or extension storage exists yet. |
| Private or sensitive activity reaching storage | Default-deny versioned policy, TTL, pause latch and conservative sanitizer helpers with synthetic negative tests. | No trusted collector classification or ingestion enforcement exists; sanitizer heuristics cannot prove privacy. Collection remains disabled. |
| Sensitive information in security audit | Fixed event/actor categories, no payload, source or device identifiers, IPs or credentials, bounded retention and owner-only access. | Audit is not a full record of every failed request; OS and third-party logs are outside this guarantee. |
| Restoring old permissions or credentials | Restore invalidates owner sessions and codes, revokes devices and pauses policy and sources. Synthetic frozen restore smoke and migration tests cover supported revisions. | Owner must bootstrap and pair again; unknown security schemas fail closed. |

Security review must be repeated when new network transports, adapters, data
flows or privileges are introduced. Remote HTTPS needs explicit private
interface selection, trusted certificate validation, firewall restrictions,
HTTPS-only peer/Host/Origin checks and Secure cookies before it can be enabled.
An owner policy update must not resume the local latch once application shutdown
or scheduler stopping begins, even if a running handler has not finished yet.
Private listener startup must recheck readiness after asynchronous work and
close its socket if shutdown or scheduler stopping is observed before success.
Shutdown attempts the remaining cleanup steps even if listener or audit cleanup
fails; the failure is still reported and capture stays paused.
During startup, each successfully constructed resource is registered for cleanup
before the next step; a cleanup error does not skip the remaining resources.
Device and owner checks do not substitute for those requirements. The model
server and database must not expose network listeners. Physical compromise,
malware with the owner's privileges, backups already exported, and filesystem
forensics are not solved by these controls.

The frozen loopback diagnostic smoke sends synthetic canaries in a query and a
malformed login body, and checks captured stdout/stderr. An invalid HTTP request
must produce a warning as a positive control for the capture. This covers only
those tested paths and process streams, not all logs or external components.

The consent form can prepare scopes for up to 64 registered sources in one
explicit replacement. It shows the full selection for confirmation, preserves
existing denies, refreshes the source/device snapshot before submitting, and
always saves a paused policy. The dedicated registered-policy endpoint checks
all selected source identities, device scopes and revocations in the same
writer transaction as the policy update; existing denies cannot be removed by
that endpoint. The general owner policy endpoint retains its existing contract.
A device can still be revoked after policy commit; runtime authorization denies
it. Source capability remains unverified, and a saved grant is not proof of a
trusted adapter or enabled collection.

Owner login, logout and session checks use a 15-second browser active-time
deadline. An accepted login is displayed only after `/auth/me` confirms the
owner session; an unexpected response or timeout displays an unknown state and
hides owner controls until a new check. The password input is reset immediately.
Logout uses a fresh CSRF token, and a late CSRF result cannot start the request.
A sent request may still complete after a timeout; the client does not retry it
automatically, and a later check is only a point-in-time observation. An
unsettled browser operation retains its local mutation slot. Suspension can
delay the deadline; the deadline is not a server-side cancellation guarantee.
