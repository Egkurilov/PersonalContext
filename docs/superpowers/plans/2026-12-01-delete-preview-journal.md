# PC-003 journal validation for deletion previews

FR-07 requires suppressed event and content identities to stay hidden. The
preview must not rely solely on an in-process recovery flag. Validate the bound
DPAPI journal outside the single writer and refuse marked identities or a
corrupt/mismatched journal. Authenticate first and re-read the event on the
writer after the scan; fail closed if identity, content presence, binding,
expiry or the in-process recovery generation changed.

1. Reproduce synthetic full-event and content-only markers written without the
   latch, and a corrupt journal; preview and confirmation must not expose counts.
2. Limit concurrent journal scans to one, retain the slot until a cancelled
   worker actually finishes and do not hold the SQLite writer while scanning.
3. Check same-process races, session revocation and normal deletion; test with
   synthetic Windows data. Document that out-of-band journal writes after the
   scan, storage rollback and unobserved clock changes remain unverified.
