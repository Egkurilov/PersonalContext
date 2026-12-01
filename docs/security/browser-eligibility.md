# Dormant browser eligibility snapshots

The unregistered `createEligibilityReader` accepts a browser API supplied by a
trusted caller, a fresh authorization check and a revocation-linked abort
signal. Before every browser read it checks authorization and the existing idle
permission. It does not request permissions or register listeners itself. It returns
numeric tab and window IDs and an opaque in-memory revision when two samples agree: idle state is
`active`, the same normal window is focused and not minimized, and exactly one
active tab in that window is explicitly non-incognito. All errors, missing
fields, denied permissions, policy failures, cancellation and timeouts return
no result. It never accesses or returns the tab's URL or title; a browser API
may still include them in its transient return object.
Chromium documents the [idle permission and states](https://developer.chrome.com/docs/extensions/reference/api/idle)
and the [sensitive tab properties](https://developer.chrome.com/docs/extensions/reference/api/tabs).

A separately invoked `startLifecycleFence` checks authorization and idle
permission before attaching listeners. Tab activation, updates, removal or
replacement, window focus changes, idle changes, permission removal and worker
suspension invalidate the current revision without inspecting event arguments.
Cancellation logically closes the fence and attempts to remove every listener;
registration errors also fail closed. If removal throws, this API object is
blocked from re-registration in the worker. Only one fence per API object in a worker
is allowed, and a pending browser permission call blocks another startup until
it settles. A fresh worker has different opaque tokens. The caller must recheck
the returned revision before using an observation and coordinate its eventual
commit with authorization and cancellation; the fence itself cannot make an
asynchronous storage commit atomic with browser events.

A stalled browser call can outlive cancellation, so the reader refuses another
call on that instance until the underlying call settles. This is not a global
cross-worker lock. The caller must pass the real browser API and independently
enforce consent, filters, source identity and cancellation. Two matching
snapshots do not prove uninterrupted foreground visibility, absence of a
missed or delayed events, navigation identity, or safe URL and content
classification. Neither module is registered by the production worker and real
collection remains disabled. Synthetic tests use mocked APIs only.
