import assert from "node:assert/strict";
import { test } from "node:test";
import { transition as rawTransition } from "./transition.ts";

const transition = (state, observation, now) => rawTransition(state, observation, now, 15_000);

const active = (tabId, navigationId = 0) => ({
  tabId, navigationId, focused: true, visible: true, active: true,
  unlocked: true, idle: false, allowed: true, private: false,
});

test("switches and navigation close only the active interval", () => {
  let state = transition(null, active(1), 0).state;
  for (const now of [15_000, 30_000, 45_000]) {
    const result = transition(state, active(1), now);
    assert.deepEqual(result.closed, []);
    state = result.state;
  }
  let result = transition(state, active(2), 60_000);
  assert.deepEqual(result.closed, [{ tabId: 1, navigationId: 0, start: 0, end: 60_000 }]);
  result = transition(result.state, active(2, 1), 65_000);
  assert.deepEqual(result.closed, [{ tabId: 2, navigationId: 0, start: 60_000, end: 65_000 }]);
});

test("private, denied, idle, invisible and unfocused observations do not open intervals", () => {
  for (const change of [{ private: true }, { private: undefined }, { allowed: false },
    { unlocked: false }, { idle: true }, { idle: undefined }, { visible: false }, { focused: false }, { active: false }]) {
    const result = transition(null, { ...active(1), ...change }, 100);
    assert.equal(result.state, null);
    assert.deepEqual(result.closed, []);
    const open = transition(null, active(1), 100).state;
    const stopped = transition(open, { ...active(1), ...change }, 200);
    assert.deepEqual(stopped.closed, [{ tabId: 1, navigationId: 0, start: 100, end: 200 }]);
    assert.equal(stopped.state, null);
  }
});

test("time reversal or invalid timestamps discard pending state without emitting", () => {
  const state = transition(null, active(1), 100).state;
  for (const now of [99, -1, NaN, Infinity, 1.5, Number.MAX_SAFE_INTEGER + 1]) {
    assert.deepEqual(transition(state, active(2), now), { state: null, closed: [] });
  }
});

test("malformed identity cannot open an interval and zero-length intervals are omitted", () => {
  for (const bad of [-1, 0.1, NaN, Number.MAX_SAFE_INTEGER + 1]) {
    assert.equal(transition(null, active(bad), 1).state, null);
    assert.equal(transition(null, active(1, bad), 1).state, null);
  }
  const state = transition(null, active(1), 5).state;
  assert.deepEqual(transition(state, null, 5).closed, []);
  assert.deepEqual(transition(null, undefined, 5), { state: null, closed: [] });
});

test("a long observation gap ends at the last confirmed sample", () => {
  let state = transition(null, active(1), 0).state;
  state = transition(state, active(1), 10_000).state;
  const resumed = rawTransition(state, active(1), 25_001, 15_000);
  assert.deepEqual(resumed.closed, [{ tabId: 1, navigationId: 0, start: 0, end: 10_000 }]);
  assert.deepEqual(resumed.state, { tabId: 1, navigationId: 0, start: 25_001, observed: 25_001 });
  assert.deepEqual(rawTransition(state, null, 25_001, 15_000).closed, resumed.closed);
  assert.deepEqual(rawTransition(transition(null, active(1), 0).state, null, 15_001, 15_000).closed, []);
  assert.deepEqual(rawTransition(state, null, 25_000, 15_000).closed,
    [{ tabId: 1, navigationId: 0, start: 0, end: 25_000 }]);
});

test("invalid continuity limits fail closed without emitting", () => {
  const state = transition(null, active(1), 0).state;
  for (const limit of [undefined, 0, -1, NaN, 0.5, Infinity, 15_001, Number.MAX_SAFE_INTEGER + 1]) {
    assert.deepEqual(rawTransition(state, active(1), 10, limit), { state: null, closed: [] });
  }
});

test("heartbeat bound and fifteen-minute split hold across a tab switch", () => {
  assert.deepEqual(rawTransition(null, active(1), 0, 15_001), { state: null, closed: [] });
  let state = rawTransition(null, active(1), 0, 15_000).state;
  for (let now = 15_000; now < 900_000; now += 15_000) {
    state = rawTransition(state, active(1), now, 15_000).state;
  }
  state = rawTransition(state, active(1), 895_000, 15_000).state;
  const switched = rawTransition(state, active(2), 905_000, 15_000);
  assert.deepEqual(switched.closed, [
    { tabId: 1, navigationId: 0, start: 0, end: 900_000 },
    { tabId: 1, navigationId: 0, start: 900_000, end: 905_000 },
  ]);
  assert.equal(switched.state.tabId, 2);
});

test("continuous activity splits without double counting", () => {
  let state = rawTransition(null, active(1), 0, 15_000).state;
  const closed = [];
  for (let now = 15_000; now <= 1_815_000; now += 15_000) {
    const result = rawTransition(state, active(1), now, 15_000);
    closed.push(...result.closed);
    state = result.state;
  }
  closed.push(...rawTransition(state, null, 1_815_000, 15_000).closed);
  assert.deepEqual(closed.map((item) => [item.start, item.end]),
    [[0, 900_000], [900_000, 1_800_000], [1_800_000, 1_815_000]]);
});
