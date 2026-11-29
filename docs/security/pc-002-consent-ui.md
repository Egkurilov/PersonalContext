# PC-002: owner consent interface

The owner-only consent panel reads the versioned policy and displays existing grants, effective pause and expiry. It lists registered sources and checks device revocation before offering an explicit source/scope selection. Confirmation replaces previous allow/grant entries, preserves denies and saves a policy with a maximum 24-hour lifetime and `paused=true`; it does not change the source's own pause state or enable a collector. Device status can change after the UI snapshot: server-side device and source checks remain authoritative. The panel does not collect activity.

Pause uses the existing stop switch. Confirmed withdrawal submits a paused policy with an empty allow list and no grants, retaining deny entries. Origin, owner session, CSRF, version checks and latch behavior are enforced by the existing server. A concurrent policy change can make withdrawal fail; the panel reports an unconfirmed result and reloads state. Offline devices may retain their previous policy until its expiry. Withdrawal does not delete prior data; full deletion remains PC-012 work.

No schema change or new dependency is required. Rollback removes the panel; policy changes already saved remain in the database. Tests use synthetic sources only.
