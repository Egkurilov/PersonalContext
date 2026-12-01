import assert from "node:assert/strict";
import { test } from "node:test";
import { startLifecycleFence } from "./lifecycle.ts";

function event() {
  const listeners = new Set();
  return { listeners, addListener(fn) { listeners.add(fn); }, removeListener(fn) { listeners.delete(fn); },
    fire(value) { for (const fn of listeners) fn(value); } };
}
function fixture() {
  const events = Array.from({ length: 8 }, event), controller = new AbortController();
  const browser = { tabs: { onActivated: events[0], onUpdated: events[1], onRemoved: events[2], onReplaced: events[3] },
    windows: { onFocusChanged: events[4] }, idle: { onStateChanged: events[5] },
    permissions: { onRemoved: events[6], contains: async () => true }, runtime: { onSuspend: events[7] } };
  return { events, browser, controller, allowed: async () => true };
}

test("each browser lifecycle event invalidates the opaque snapshot without reading payload", async () => {
  const f = fixture(), fence = await startLifecycleFence(f.browser, f.controller.signal, f.allowed);
  assert.ok(fence);
  for (const event of f.events) {
    const token = fence.snapshot(), payload = new Proxy({}, { get() { throw new Error("must not inspect event"); } });
    event.fire(payload);
    assert.equal(fence.valid(token), false);
    assert.equal(token.signal.aborted, true);
    assert.ok(fence.valid(fence.snapshot()));
    assert.equal(fence.snapshot().signal.aborted, false);
  }
  fence.dispose();
  assert.ok(f.events.every((item) => item.listeners.size === 0));
  assert.equal(fence.snapshot(), null);
});

test("denied, aborted and incomplete setup never leaves listeners registered", async () => {
  const denied = fixture();
  assert.equal(await startLifecycleFence(denied.browser, denied.controller.signal, async () => false), null);
  assert.ok(denied.events.every((item) => item.listeners.size === 0));
  const missing = fixture();
  missing.browser.permissions.contains = async () => false;
  assert.equal(await startLifecycleFence(missing.browser, missing.controller.signal, missing.allowed), null);
  assert.ok(missing.events.every((item) => item.listeners.size === 0));
  const failed = fixture();
  failed.events[4].addListener = (fn) => { failed.events[4].listeners.add(fn); throw new Error("synthetic"); };
  assert.equal(await startLifecycleFence(failed.browser, failed.controller.signal, failed.allowed), null);
  assert.ok(failed.events.every((item) => item.listeners.size === 0));
  const aborted = fixture();
  aborted.events[3].addListener = (fn) => { aborted.events[3].listeners.add(fn); aborted.controller.abort(); };
  assert.equal(await startLifecycleFence(aborted.browser, aborted.controller.signal, aborted.allowed), null);
  assert.ok(aborted.events.every((item) => item.listeners.size === 0));
  const withdrawn = fixture();
  let checks = 0;
  assert.equal(await startLifecycleFence(withdrawn.browser, withdrawn.controller.signal, async () => ++checks === 1), null);
  assert.ok(withdrawn.events.every((item) => item.listeners.size === 0));
});

test("abort disposes a live fence and a new worker cannot validate its tokens", async () => {
  const f = fixture(), first = await startLifecycleFence(f.browser, f.controller.signal, f.allowed);
  const token = first.snapshot();
  f.controller.abort();
  assert.equal(first.valid(token), false);
  assert.equal(token.signal.aborted, true);
  assert.ok(f.events.every((item) => item.listeners.size === 0));
  const other = fixture(), second = await startLifecycleFence(other.browser, other.controller.signal, other.allowed);
  assert.equal(second.valid(token), false);
  second.dispose();
});

test("late permission response cannot register listeners after cancellation", async () => {
  const f = fixture();
  let release, entered, calls = 0;
  const started = new Promise((resolve) => { entered = resolve; });
  f.browser.permissions.contains = async () => { calls++; entered(); return await new Promise((resolve) => { release = resolve; }); };
  const pending = startLifecycleFence(f.browser, f.controller.signal, f.allowed);
  await started;
  f.controller.abort();
  assert.equal(await pending, null);
  assert.equal(await startLifecycleFence(f.browser, new AbortController().signal, f.allowed), null);
  assert.equal(calls, 1);
  release(true);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.ok(f.events.every((item) => item.listeners.size === 0));
  f.browser.permissions.contains = async () => true;
  const next = await startLifecycleFence(f.browser, new AbortController().signal, f.allowed);
  assert.ok(next);
  next.dispose();
});

test("only one live fence can own browser listeners", async () => {
  const f = fixture(), first = await startLifecycleFence(f.browser, f.controller.signal, f.allowed);
  assert.ok(first);
  assert.equal(await startLifecycleFence(f.browser, f.controller.signal, f.allowed), null);
  first.dispose();
  const next = await startLifecycleFence(f.browser, f.controller.signal, f.allowed);
  assert.ok(next);
  next.dispose();
});

test("failed listener removal closes the fence and blocks re-registration", async () => {
  const f = fixture(), fence = await startLifecycleFence(f.browser, f.controller.signal, f.allowed);
  const token = fence.snapshot();
  f.events[0].removeListener = () => { throw new Error("synthetic"); };
  fence.dispose();
  f.events[0].fire();
  assert.equal(fence.valid(token), false);
  assert.equal(await startLifecycleFence(f.browser, f.controller.signal, f.allowed), null);
});
