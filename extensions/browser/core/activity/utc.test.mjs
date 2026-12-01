import assert from "node:assert/strict";
import { test } from "node:test";
import { toUtcInterval } from "./utc.ts";

const anchor = 1_767_225_600_000;
const sample = (mono, wall) => ({ mono, wall });

test("maps a monotonic interval into exact UTC milliseconds", () => {
  assert.deepEqual(toUtcInterval({ start: 1000, end: 61_000 }, sample(1000, anchor), sample(61_100, anchor + 60_100)), {
    started_at: "2026-01-01T00:00:00.000Z", ended_at: "2026-01-01T00:01:00.000Z",
    observed_at: "2026-01-01T00:01:00.100Z", duration_ms: 60_000,
  });
});

test("permits bounded positive drift while keeping the observed wall time honest", () => {
  const result = toUtcInterval({ start: 1000, end: 2000 }, sample(500, anchor), sample(2500, anchor + 2500));
  assert.equal(result.started_at, "2026-01-01T00:00:00.500Z");
  assert.equal(result.ended_at, "2026-01-01T00:00:01.500Z");
  assert.equal(result.observed_at, "2026-01-01T00:00:02.500Z");
  assert.equal(result.duration_ms, 1000);
});

test("rejects observed wall-clock jumps, backward time and invalid anchors", () => {
  const interval = { start: 1000, end: 2000 }, start = sample(1000, anchor);
  for (const end of [sample(2000, anchor - 1), sample(2000, anchor + 3001), sample(999, anchor + 1000),
    sample(2000, anchor + 999), sample(2000.5, anchor + 1000), sample(2000, NaN)]) {
    assert.equal(toUtcInterval(interval, start, end), null);
  }
});

test("rejects gaps beyond heartbeat, malformed intervals and out-of-range dates", () => {
  const start = sample(1000, anchor), end = sample(2000, anchor + 1000);
  for (const interval of [{ start: 1000, end: 1000 }, { start: 2000, end: 1000 },
    { start: 1000, end: 901_001 }, { start: -1, end: 2000 }, { start: NaN, end: 2000 }]) {
    assert.equal(toUtcInterval(interval, start, end), null);
  }
  assert.equal(toUtcInterval({ start: 16_001, end: 17_001 }, start, sample(17_001, anchor + 16_001)), null);
  assert.equal(toUtcInterval({ start: 1000, end: 2000 }, start, sample(17_001, anchor + 16_001)), null);
  assert.equal(toUtcInterval({ start: 1000, end: 2000 }, sample(1000, 253402300799999), sample(2000, 253402300800999)), null);
  const hostile = { get start() { throw new Error("synthetic"); }, end: 2000 };
  assert.equal(toUtcInterval(hostile, start, end), null);
});

test("preserves an interval crossing a UTC date boundary without double counting", () => {
  const start = Date.parse("2026-03-29T23:59:59.500Z");
  const value = toUtcInterval({ start: 0, end: 1000 }, sample(0, start), sample(1000, start + 1000));
  assert.equal(value.started_at, "2026-03-29T23:59:59.500Z");
  assert.equal(value.ended_at, "2026-03-30T00:00:00.500Z");
  assert.equal(value.duration_ms, 1000);
});

test("large monotonic origins preserve millisecond precision", () => {
  const mono = Number.MAX_SAFE_INTEGER - 2000;
  const value = toUtcInterval({ start: mono, end: mono + 1000 }, sample(mono, anchor), sample(mono + 1000, anchor + 1000));
  assert.equal(value.started_at, "2026-01-01T00:00:00.000Z");
  assert.equal(value.ended_at, "2026-01-01T00:00:01.000Z");
  assert.equal(value.duration_ms, 1000);
});
