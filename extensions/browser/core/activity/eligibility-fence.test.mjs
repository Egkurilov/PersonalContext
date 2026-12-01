import assert from "node:assert/strict";
import { test } from "node:test";
import { startLifecycleFence } from "./lifecycle.ts";
import { createEligibilityReader } from "./eligibility.ts";

const event = () => {
  const listeners = new Set();
  return { addListener: (fn) => listeners.add(fn), removeListener: (fn) => listeners.delete(fn),
    fire: () => { for (const fn of listeners) fn(); } };
};

test("an intervening navigation invalidates identical samples and prevents further reads", async () => {
  const changed = event(), controller = new AbortController();
  const browser = { tabs: { onActivated: event(), onUpdated: changed, onRemoved: event(), onReplaced: event(),
    query: async () => { changed.fire(); return [{ id: 4, windowId: 8, active: true, incognito: false }]; } },
  windows: { onFocusChanged: event(), getLastFocused: async () => ({ id: 8, focused: true, state: "normal", type: "normal" }) },
  idle: { onStateChanged: event(), queryState: async () => "active" },
  permissions: { onRemoved: event(), contains: async () => true }, runtime: { onSuspend: event() } };
  const fence = await startLifecycleFence(browser, controller.signal, async () => true);
  const read = createEligibilityReader(browser, fence);
  assert.equal(await read(controller.signal, async () => true), null);
  fence.dispose();
});

test("missing or disposed fence fails before invoking browser APIs", async () => {
  let called = false;
  const browser = { permissions: { contains: async () => { called = true; return true; } } };
  const signal = new AbortController().signal;
  assert.equal(await createEligibilityReader(browser, null)(signal, async () => true), null);
  assert.equal(called, false);
});

test("the returned revision becomes invalid when the tab changes afterwards", async () => {
  const changed = event(), controller = new AbortController();
  const browser = { tabs: { onActivated: event(), onUpdated: changed, onRemoved: event(), onReplaced: event(),
    query: async () => [{ id: 4, windowId: 8, active: true, incognito: false }] },
  windows: { onFocusChanged: event(), getLastFocused: async () => ({ id: 8, focused: true, state: "normal", type: "normal" }) },
  idle: { onStateChanged: event(), queryState: async () => "active" },
  permissions: { onRemoved: event(), contains: async () => true }, runtime: { onSuspend: event() } };
  const fence = await startLifecycleFence(browser, controller.signal, async () => true);
  const result = await createEligibilityReader(browser, fence)(controller.signal, async () => true);
  assert.ok(fence.valid(result.revision));
  changed.fire();
  assert.equal(fence.valid(result.revision), false);
  fence.dispose();
});
