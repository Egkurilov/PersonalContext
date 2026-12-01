import assert from "node:assert/strict";
import { test } from "node:test";
import { transition as rawTransition } from "./transition.ts";

const transition = (state, observation, now) => rawTransition(state, observation, now, 60_000);

const active = (tabId, navigationId = 0) => ({
  tabId, navigationId, focused: true, visible: true, active: true,
  unlocked: true, idle: false, allowed: true, private: false,
});

test("switches and navigation close only the active interval", () => {
  let state = transition(null, active(1), 0).state;
  let result = transition(state, active(1), 20_000);
  assert.equal(result.closed, null);
  state = result.state;
  result = transition(state, active(2), 60_000);
  assert.deepEqual(result.closed, { tabId: 1, navigationId: 0, start: 0, end: 60_000 });
  result = transition(result.state, active(2, 1), 65_000);
  assert.deepEqual(result.closed, { tabId: 2, navigationId: 0, start: 60_000, end: 65_000 });
});

test("private, denied, idle, invisible and unfocused observations do not open intervals", () => {
  for (const change of [{ private: true }, { private: undefined }, { allowed: false },
    { unlocked: false }, { idle: true }, { idle: undefined }, { visible: false }, { focused: false }, { active: false }]) {
    const result = transition(null, { ...active(1), ...change }, 100);
    assert.equal(result.state, null);
    assert.equal(result.closed, null);
    const open = transition(null, active(1), 100).state;
    const stopped = transition(open, { ...active(1), ...change }, 200);
    assert.deepEqual(stopped.closed, { tabId: 1, navigationId: 0, start: 100, end: 200 });
    assert.equal(stopped.state, null);
  }
});

test("time reversal or invalid timestamps discard pending state without emitting", () => {
  const state = transition(null, active(1), 100).state;
  for (const now of [99, -1, NaN, Infinity, 1.5, Number.MAX_SAFE_INTEGER + 1]) {
    assert.deepEqual(transition(state, active(2), now), { state: null, closed: null });
  }
});

test("malformed identity cannot open an interval and zero-length intervals are omitted", () => {
  for (const bad of [-1, 0.1, NaN, Number.MAX_SAFE_INTEGER + 1]) {
    assert.equal(transition(null, active(bad), 1).state, null);
    assert.equal(transition(null, active(1, bad), 1).state, null);
  }
  const state = transition(null, active(1), 5).state;
  assert.equal(transition(state, null, 5).closed, null);
});

test("a long observation gap ends at the last confirmed sample", () => {
  let state = transition(null, active(1), 0).state;
  state = transition(state, active(1), 10_000).state;
  const resumed = rawTransition(state, active(1), 80_001, 60_000);
  assert.deepEqual(resumed.closed, { tabId: 1, navigationId: 0, start: 0, end: 10_000 });
  assert.deepEqual(resumed.state, { tabId: 1, navigationId: 0, start: 80_001, observed: 80_001 });
  assert.deepEqual(rawTransition(state, null, 80_001, 60_000).closed, resumed.closed);
  assert.equal(rawTransition(transition(null, active(1), 0).state, null, 60_001, 60_000).closed, null);
  assert.deepEqual(rawTransition(state, null, 70_000, 60_000).closed,
    { tabId: 1, navigationId: 0, start: 0, end: 70_000 });
});

test("invalid continuity limits fail closed without emitting", () => {
  const state = transition(null, active(1), 0).state;
  for (const limit of [undefined, 0, -1, NaN, 0.5, Infinity, Number.MAX_SAFE_INTEGER + 1]) {
    assert.deepEqual(rawTransition(state, active(1), 10, limit), { state: null, closed: null });
  }
});
