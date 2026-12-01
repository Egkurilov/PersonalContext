import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { sendIngestBatchWithRetry } from "../src/ingestRetry.ts";

const device = "22222222-2222-4222-8222-222222222222";
const token = "s".repeat(43);
const events = [{ device_id: device, event_id: "synthetic-id" }];
const opts = () => ({ signal: new AbortController().signal, allowed: async () => true, maxElapsedMs: 6000 });
const accepted = () => new Response('{"results":["duplicate"],"codes":[null]}', {
  status: 200, headers: { "Content-Type": "application/json" },
});
afterEach(() => mock.restoreAll());

test("server delay is respected using monotonic elapsed time", async () => {
  mock.method(Math, "random", () => 0);
  const observations = [];
  mock.method(globalThis, "fetch", async () => {
    observations.push(performance.now());
    return observations.length === 1 ? new Response(null, { status: 503, headers: { "Retry-After": "1" } }) : accepted();
  });
  await sendIngestBatchWithRetry(device, token, events, opts());
  assert.equal(observations.length, 2);
  assert.ok(observations[1] - observations[0] >= 1000);
});

test("a small forward wall-clock change cannot shorten an HTTP-date delay", async () => {
  mock.method(Math, "random", () => 0);
  const baseWall = Date.now(), baseMono = performance.now();
  let shifted = false;
  mock.method(Date, "now", () => baseWall + performance.now() - baseMono + (shifted ? 1000 : 0));
  const target = Math.ceil((baseWall + 1600) / 1000) * 1000, observations = [];
  mock.method(globalThis, "fetch", async () => {
    observations.push(performance.now());
    if (observations.length === 1) {
      shifted = true;
      return new Response(null, { status: 503, headers: { "Retry-After": new Date(target).toUTCString() } });
    }
    return accepted();
  });
  await sendIngestBatchWithRetry(device, token, events, opts());
  assert.equal(observations.length, 2);
  assert.ok(observations[1] - observations[0] >= target - baseWall - 30);
});
