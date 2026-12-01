# Dormant browser eligibility snapshots

The unregistered `createEligibilityReader` accepts a browser API supplied by a
trusted caller, a fresh authorization check and a revocation-linked abort
signal. Before every browser read it checks authorization and the existing idle
permission. It does not request permissions or register listeners. It returns
only a numeric tab ID and window ID when two samples agree: idle state is
`active`, the same normal window is focused and not minimized, and exactly one
active tab in that window is explicitly non-incognito. All errors, missing
fields, denied permissions, policy failures, cancellation and timeouts return
no result. It never accesses or returns the tab's URL or title; a browser API
may still include them in its transient return object.
Chromium documents the [idle permission and states](https://developer.chrome.com/docs/extensions/reference/api/idle)
and the [sensitive tab properties](https://developer.chrome.com/docs/extensions/reference/api/tabs).

A stalled browser call can outlive cancellation, so the reader refuses another
call on that instance until the underlying call settles. This is not a global
cross-worker lock. The caller must pass the real browser API and independently
enforce consent, filters, source identity and cancellation. Two matching
snapshots do not prove uninterrupted foreground visibility, absence of a
missed lock or tab change between reads, navigation identity, or safe URL and
content classification. No production worker calls this module and real
collection remains disabled. Synthetic tests use mocked APIs only.
