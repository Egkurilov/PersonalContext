import assert from "node:assert/strict";
import { test } from "node:test";
import { advance } from "./timed.ts";

const wall = 1_767_225_600_000;
const sample = (mono, offset = 0) => ({ mono, wall: wall + mono + offset });
const active = (tabId, changes = {}) => ({ tabId, navigationId: 0, focused: true, visible: true,
  active: true, unlocked: true, idle: false, allowed: true, private: false, ...changes });

test("switch closes a timed interval and starts the next tab", () => {
  const first = advance(null, active(1), sample(0), 15_000);
  const next = advance(first.state, active(2), sample(1000), 15_000);
  assert.deepEqual(next.closed, [{ tabId: 1, navigationId: 0, started_at: "2026-01-01T00:00:00.000Z",
    ended_at: "2026-01-01T00:00:01.000Z", observed_at: "2026-01-01T00:00:01.000Z", duration_ms: 1000 }]);
  assert.equal(next.state.active.tabId, 2);
});

test("long gaps close at the last observation without inventing time", () => {
  let state = advance(null, active(1), sample(0), 15_000).state;
  state = advance(state, active(1), sample(10_000), 15_000).state;
  const next = advance(state, active(1), sample(30_000), 15_000);
  assert.equal(next.closed[0].duration_ms, 10_000);
  assert.equal(next.closed[0].observed_at, "2026-01-01T00:00:10.000Z");
  assert.equal(next.state.active.start, 30_000);
});

test("private observations close the old interval and never open a new one", () => {
  const state = advance(null, active(1), sample(0), 15_000).state;
  const next = advance(state, active(2, { private: true }), sample(1000), 15_000);
  assert.equal(next.state, null);
  assert.equal(next.closed[0].duration_ms, 1000);
});

test("observed wall-clock reversal or jump drops pending state", () => {
  const state = advance(null, active(1), sample(1000), 15_000).state;
  for (const clock of [sample(2000, -3000), sample(2000, 3000), sample(999), { mono: 2000, wall: NaN }]) {
    assert.deepEqual(advance(state, active(1), clock, 15_000), { state: null, closed: [] });
  }
});

test("fifteen-minute split preserves all duration through a switch", () => {
  let state = advance(null, active(1), sample(0), 15_000).state;
  for (let now = 15_000; now <= 885_000; now += 15_000) state = advance(state, active(1), sample(now), 15_000).state;
  state = advance(state, active(1), sample(895_000), 15_000).state;
  const next = advance(state, active(2), sample(905_000), 15_000);
  assert.deepEqual(next.closed.map((item) => item.duration_ms), [900_000, 5000]);
  assert.equal(next.closed[0].ended_at, next.closed[1].started_at);
  assert.equal(next.closed.reduce((sum, item) => sum + item.duration_ms, 0), 905_000);
});

test("invalid state and missing clock fail closed", () => {
  const state = advance(null, active(1), sample(0), 15_000).state;
  assert.deepEqual(advance({ ...state, last: sample(1) }, active(1), sample(1000), 15_000), { state: null, closed: [] });
  assert.deepEqual(advance(null, active(1), null, 15_000), { state: null, closed: [] });
});

test("accumulated clock drift drops the interval even if each step is small", () => {
  let state = advance(null, active(1), sample(0), 15_000).state;
  for (let step = 1; step <= 40; step++) {
    const result = advance(state, active(1), sample(step * 1000, step * 50), 15_000);
    assert.ok(result.state);
    state = result.state;
  }
  assert.deepEqual(advance(state, active(1), sample(41_000, 2050), 15_000), { state: null, closed: [] });
});

test("successive full segments share exact boundaries", () => {
  let state = advance(null, active(1), sample(0), 15_000).state;
  const closed = [];
  for (let now = 15_000; now <= 1_815_000; now += 15_000) {
    const result = advance(state, active(1), sample(now), 15_000);
    assert.ok(result.state);
    closed.push(...result.closed);
    state = result.state;
  }
  closed.push(...advance(state, null, sample(1_815_000), 15_000).closed);
  assert.deepEqual(closed.map((item) => item.duration_ms), [900_000, 900_000, 15_000]);
  assert.equal(closed[0].ended_at, closed[1].started_at);
  assert.equal(closed[1].ended_at, closed[2].started_at);
});
