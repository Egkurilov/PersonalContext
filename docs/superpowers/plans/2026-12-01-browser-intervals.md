# PC-007 Browser Intervals Implementation Plan

**Goal:** Build a pure interval transition for the future browser adapter without enabling capture.

**Architecture:** A caller provides a validated point-in-time observation and monotonic timestamp. The transition keeps one eligible tab in memory and emits a completed interval on a switch or loss of eligibility. Invalid time drops state without emitting; observed private, unfocused, idle, invisible or unapproved tabs never open an interval. This is not a trusted browser adapter, persistence, retry or a production collector.

**Tech stack:** TypeScript, Node's built-in test runner, existing frontend TypeScript compiler.

### Interval transition

**Files:** `extensions/browser/core/activity/transition.ts`, `extensions/browser/core/activity/transition.test.mjs`.

1. Add synthetic tests for focused tab A, background tab B, changing the active tab, private/idle/focus loss, repeated snapshots, and backward/invalid time. Assert no output for private observations or corrupt time.
2. Run `node --test extensions/browser/core/activity/transition.test.mjs`; it must fail before the module exists.
3. Implement a side-effect-free transition returning the next in-memory state and at most one closed interval. An observation is eligible only when its `tabId` and navigation identifier are non-negative safe integers; `focused`, `visible`, `active`, `unlocked`, `allowed` are all exactly `true`; and `idle` and `private` are exactly `false`. Accept only non-negative safe integer monotonic milliseconds. On time reversal discard state and output; otherwise close an old interval before opening a different eligible tab.
4. Run the node test and `frontend/node_modules/.bin/tsc --noEmit --strict --target es2022 --module nodenext --moduleResolution nodenext extensions/browser/core/activity/transition.ts`; both must pass.
5. Review the diff for storage, networking and OS/browser APIs; none are permitted in this component. Record that actual MV3 signals, SPA navigation, suspend/restart, opt-in and device acceptance remain open. Commit exact files only.

6. Require the future adapter to supply a positive maximum observation gap in monotonic milliseconds. If a gap exceeds this bound, close at the last observation and start a fresh interval only for a newly eligible observation. An invalid limit discards state. A clock that stops during system sleep or a missed change within the bound remains undetectable; the adapter must handle lifecycle signals independently.

7. Enforce the contract's maximum 15-second heartbeat and split emitted intervals at 15 minutes. A transition returns an array because a switch immediately after the boundary can close two segments. Test continuous activity, navigation at the boundary, excessive heartbeat and no double-counting. This change only handles monotonic bookkeeping; trusted browser signals, UTC conversion, sleep and durable event delivery remain unimplemented.

8. Add an unregistered browser eligibility reader using a trusted injected Chromium API and fresh authorization. Require idle permission, active/unlocked state, a focused non-minimized normal window and one active non-private tab; re-read and compare before returning only numeric IDs. Test denied permissions, policy/cancellation, malformed values, focus/tab/idle races, stalled API calls and no title/URL output with synthetic mocks. These snapshots cannot prove uninterrupted visibility, navigation identity, session unlock across missed transitions or consent by themselves. Do not register events, request permissions or enable collection.

9. Add an explicit, dormant lifecycle fence for browser window, tab, idle, permission and worker-suspend events. The caller must authorize before registration and cancel on withdrawal. Every event invalidates an opaque in-memory token without reading event payloads; partial registration and abort dispose the fence. Require the eligibility reader to validate the same token throughout its asynchronous observations. Test intervening events, failed registration, abort and worker replacement with synthetic event emitters only. No listener is registered by the application.

10. Give each lifecycle revision an abort signal and connect it to an optional IndexedDB transaction abort. Add a dormant enqueue wrapper that requires a live revision, revocation-linked cancellation and fresh authorization before accepting a caller-sanitized item. Synthetic tests must show an observed lifecycle change or revocation before commit rolls back both item and metadata; an abort after commit is not retroactive. No collector, scheduler or production listener is enabled.

11. Bound guarded enqueue by an explicit policy expiry and a caller-supplied clock. Reject expired, invalid or observed backward clocks before reading queue input and repeat the check inside the same transaction before its final write. Combine the expiry deadline with lifecycle and owner cancellation. Test expiry and rollback during authorization and during a synthetic IndexedDB write. An unobserved wall-clock jump, event-loop stall or expiry after commit remains outside this guarantee; caller still authenticates policy and sanitizes payload.
