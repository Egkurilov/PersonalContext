import assert from "node:assert/strict";
import { test } from "node:test";
import { createEligibilityReader } from "./eligibility.ts";

function fixture() {
  const calls = [];
  const state = { allowed: true, permission: true, idle: "active", window: { id: 8, focused: true, state: "normal", type: "normal" },
    tab: { id: 4, windowId: 8, active: true, incognito: false, url: "https://synthetic.example/private", title: "Synthetic" } };
  const browser = {
    permissions: { contains: async (value) => { calls.push(["permissions", value]); return state.permission; } },
    windows: { getLastFocused: async () => { calls.push(["window"]); return { ...state.window }; } },
    tabs: { query: async (value) => { calls.push(["tabs", value]); return [{ ...state.tab }]; } },
    idle: { queryState: async (seconds) => { calls.push(["idle", seconds]); return state.idle; } },
  };
  const signal = new AbortController().signal;
  const token = { signal: new AbortController().signal }, fence = { snapshot: () => token, valid: (candidate) => candidate === token, dispose: () => {} };
  return { state, browser, calls, signal, fence, allowed: async () => state.allowed };
}

test("returns only stable active normal tab and window identifiers", async () => {
  const f = fixture();
  assert.deepEqual(await createEligibilityReader(f.browser, f.fence)(f.signal, f.allowed), { tabId: 4, windowId: 8, revision: f.fence.snapshot() });
  assert.equal(f.calls.filter(([name]) => name === "tabs").length, 2);
  assert.ok(f.calls.filter(([name]) => name === "idle").every(([, value]) => value === 60));
});

test("denies unknown, private, background, minimized, idle, locked and missing permission", async () => {
  for (const change of [
    (s) => { s.allowed = false; }, (s) => { s.permission = false; }, (s) => { s.idle = "idle"; },
    (s) => { s.idle = "locked"; }, (s) => { s.idle = "unknown"; }, (s) => { s.window.focused = false; },
    (s) => { s.window.state = "minimized"; }, (s) => { s.window.type = "popup"; },
    (s) => { s.tab.incognito = true; }, (s) => { delete s.tab.incognito; }, (s) => { s.tab.active = false; },
    (s) => { s.tab.windowId = 9; }, (s) => { s.tab.id = -1; },
  ]) {
    const f = fixture(); change(f.state);
    assert.equal(await createEligibilityReader(f.browser, f.fence)(f.signal, f.allowed), null);
    if (!f.state.allowed || !f.state.permission) assert.equal(f.calls.some(([name]) => name === "tabs"), false);
    if (f.state.idle !== "active") assert.equal(f.calls.some(([name]) => name === "tabs"), false);
  }
});

test("never reads URL or title and rejects ambiguous tab lists", async () => {
  const f = fixture();
  Object.defineProperties(f.state.tab, { url: { get() { throw new Error("must not read URL"); } },
    title: { get() { throw new Error("must not read title"); } } });
  f.browser.tabs.query = async () => [f.state.tab];
  assert.deepEqual(await createEligibilityReader(f.browser, f.fence)(f.signal, f.allowed), { tabId: 4, windowId: 8, revision: f.fence.snapshot() });
  f.browser.tabs.query = async () => [f.state.tab, f.state.tab];
  assert.equal(await createEligibilityReader(f.browser, f.fence)(f.signal, f.allowed), null);
});

test("already cancelled reads never call a browser API", async () => {
  const f = fixture(), controller = new AbortController();
  controller.abort();
  assert.equal(await createEligibilityReader(f.browser, f.fence)(controller.signal, f.allowed), null);
  assert.deepEqual(f.calls, []);
});

test("an unsupported cancellation API fails closed before browser reads", async () => {
  const f = fixture(), original = AbortSignal.any;
  try {
    AbortSignal.any = undefined;
    assert.equal(await createEligibilityReader(f.browser, f.fence)(f.signal, f.allowed), null);
    assert.deepEqual(f.calls, []);
  } finally { AbortSignal.any = original; }
});

test("a lock observed after reading the window prevents reading the tab", async () => {
  const f = fixture(), original = f.browser.windows.getLastFocused;
  f.browser.windows.getLastFocused = async () => { const window = await original(); f.state.idle = "locked"; return window; };
  assert.equal(await createEligibilityReader(f.browser, f.fence)(f.signal, f.allowed), null);
  assert.equal(f.calls.some(([name]) => name === "tabs"), false);
});

test("rejects focus, tab, idle and permission changes during the read", async () => {
  for (const change of [
    (s) => { s.window.focused = false; }, (s) => { s.tab.id = 5; }, (s) => { s.idle = "locked"; },
    (s) => { s.tab.incognito = true; }, (s) => { s.permission = false; }, (s) => { s.allowed = false; },
  ]) {
    const f = fixture(), original = f.browser.tabs.query;
    f.browser.tabs.query = async (...args) => { const result = await original(...args); change(f.state); return result; };
    assert.equal(await createEligibilityReader(f.browser, f.fence)(f.signal, f.allowed), null);
  }
});

test("errors and cancellation fail closed without starting subsequent browser reads", async () => {
  const f = fixture(), controller = new AbortController();
  f.browser.windows.getLastFocused = async () => { controller.abort(); return f.state.window; };
  assert.equal(await createEligibilityReader(f.browser, f.fence)(controller.signal, f.allowed), null);
  assert.equal(f.calls.some(([name]) => name === "tabs"), false);
  f.browser.windows.getLastFocused = async () => { throw new Error("synthetic"); };
  assert.equal(await createEligibilityReader(f.browser, f.fence)(f.signal, f.allowed), null);
});

test("a browser API that ignores cancellation keeps the reader slot until it settles", async () => {
  const f = fixture(), controller = new AbortController();
  let release, started;
  const entered = new Promise((resolve) => { started = resolve; });
  f.browser.windows.getLastFocused = async () => { started(); return await new Promise((resolve) => { release = resolve; }); };
  const read = createEligibilityReader(f.browser, f.fence), pending = read(controller.signal, f.allowed);
  await entered;
  controller.abort();
  assert.equal(await pending, null);
  assert.equal(await read(f.signal, f.allowed), null);
  release(f.state.window);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(f.calls.some(([name]) => name === "tabs"), false);
});
