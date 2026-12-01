# PC-007 Browser Metadata Sanitizer

**Goal:** Prepare browser metadata for the queue without persisting raw URL or title; keep collection disabled.

**Contract:** `docs/security/pc-002-sanitizer.md` and the shared synthetic
`tests/fixtures/sanitizer-web.json` are authoritative. Require explicit trusted
non-private ordinary context, exact allowlisted canonical host and deny priority.
Strip credentials/query/fragment; reject ambiguous URL/path encodings, controls,
sensitive paths and suspicious title/text. Do not fetch, log, retain raw input,
subscribe to events, request permissions or register a collector.

1. Run the existing shared web fixtures and additional synthetic privacy cases
   against the new browser function. Add differential tests against the Python
   sanitizer for representative Unicode, entity, percent, path and domain cases.
2. Use pinned, licensed components for HTML entity and punycode decoding; keep
   lockfile and dependency inventory in sync. Implement bounded pure components
   for text, path, domain and web normalization with no environment reads.
3. Verify frontend tests, strict TypeScript, dependency audit and bundle. Compare
   positive output and reject any browser acceptance the server would reject in
   the differential corpus. Preserve ordinary metadata when safely supported.
4. Document any parity limitations. Trusted provenance, authenticated policy,
   DOM-text extraction, integration and privacy review remain prerequisites for
   real collection; matching a finite test corpus is not proof of equivalence.
5. Add a dormant web-visit queue path that checks a caller-attested policy and
   lifecycle fence before requesting synthetic metadata, sanitizes it before
   serialization, creates a bounded schema-valid point event with a stable key,
   and rechecks authorization, expiry and cancellation in guarded enqueue.
   Test denial before metadata access, privacy filtering, duplicate retry,
   policy/lifecycle races and server-model compatibility. The caller must attest
   source, private state, sensitivity and policy provenance; the production
   extension remains disconnected and server collection remains disabled.
