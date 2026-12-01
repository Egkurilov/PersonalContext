# Dormant browser metadata sanitizer

`frontend/src/browserSanitizer` is a pure, unregistered implementation for
synthetic evaluation. It requires separately supplied trusted non-private,
ordinary context and validated owner allow/deny lists. Empty or malformed rules
reject before reading the URL; denied domains and sensitive paths reject before
reading the title. It strips URL userinfo, query and fragment, filters paths and
titles, and returns a fresh object. It does not fetch, log, persist, register
listeners or independently attest the input's provenance, consent or policy.
The dormant `enqueueSanitizedVisit` connects it to the guarded queue for synthetic
tests. It checks a locally issued lifecycle observation, supplied policy expiry,
source metadata and authorization before reading metadata, sanitizes before
serialization and rechecks authorization and lifecycle during enqueue. The
caller supplies a stable event ID. The production worker does not call it;
collection stays off.

This boundary does not authenticate the supplied browser APIs, clock, policy,
source or private/sensitivity assertions. A future trusted caller must bind the
authorization signal to policy and source revocation and avoid eagerly reading
unapproved fields. JavaScript copies cannot be securely erased. These synthetic
tests do not establish that real collection is safe or authorized.

HTML decoding uses pinned `entities` 9.0.0 (BSD-2-Clause); IDNA compatibility
uses pinned `tr46` 7.0.0 and its `punycode` 2.3.1 dependency (MIT). Their
licenses and notices must accompany any future distributed extension bundle;
the lockfile and CycloneDX dependency inventory include them. The type package
`@types/tr46` 5.0.1 is MIT and development-only.

The shared web fixtures, adversarial synthetic metadata and cross-language
checks compare the browser result against the Python sanitizer. A seeded corpus
also rejects any browser acceptance that the server rejects. These finite tests
do not establish equivalence or prove that unknown secrets and sensitive content
are excluded. The runtimes use different IDNA processing: e.g. some labels
starting with a combining mark accepted by Python are conservatively rejected
by the browser implementation. Unicode versions, URL parsing and HTML decoding
may have other differences. Real activation requires a reviewed common contract,
trusted browser classification, authenticated and current policy, DOM-content
filtering and lifecycle acceptance; none are established by this module alone.
