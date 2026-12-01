# PC-003 owner deletion client

FR-07 / privacy deletion: prepare a browser client for the preview and explicit
confirmation API. The client must use an authentic locally issued immutable
preview, validate counts and scope, obtain a fresh CSRF token for each request,
and consume the preview once before deletion. Only a received 204 confirms
success; network failures or timeout after dispatch are unconfirmed and must
not cause automatic replay. Server single-flight remains authoritative.

1. Tests first: malformed preview/CSRF, absent targets, immutable count snapshot,
   explicit confirmation, duplicate calls, delayed token and lost delete response.
2. Implement bounded client in `frontend/src/eventDeleteApi.ts`; no event list is
   available until PC-011, so do not mount an ID-entry widget as a substitute.
3. Run focused and full frontend tests, TypeScript/Vite build and security scan.
   Record that a preview is not a server-issued authorization and that the
   component is not a completed UI or lifecycle acceptance.
4. Exercise the actual client against a disposable loopback server and synthetic
   journal, then check deletion and payload-free audit. Node adapts the fetch
   calls to HTTP; this is not browser rendering or installed-app acceptance.
