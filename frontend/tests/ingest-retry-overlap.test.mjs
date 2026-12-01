import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { sendIngestBatchWithRetry } from "../src/ingestRetry.ts";

const device = "22222222-2222-4222-8222-222222222222";
const token = "s".repeat(43);
const events = [{ device_id: device, kind: "web_visit" }];
afterEach(() => mock.restoreAll());

test("an unresponsive timed-out transport cannot overlap a retry", async () => {
  const deadline = new AbortController(), outer = new AbortController();
  const timeout = AbortSignal.timeout;
  mock.method(AbortSignal, "timeout", (ms) => ms === 15000 ? deadline.signal : timeout(ms));
  mock.method(Math, "random", () => 0);
  const fetch = mock.method(globalThis, "fetch", () => {
    queueMicrotask(() => deadline.abort());
    return new Promise(() => {});
  });
  await assert.rejects(sendIngestBatchWithRetry(device, token, events, {
    signal: outer.signal, allowed: async () => true, maxElapsedMs: 2000,
  }), (error) => error.kind === "action_required" && error.delivery === "unknown");
  assert.equal(fetch.mock.callCount(), 1);
});

test("a timed-out stalled response cannot overlap a retry", async () => {
  const deadline = new AbortController(), outer = new AbortController();
  const timeout = AbortSignal.timeout;
  mock.method(AbortSignal, "timeout", (ms) => ms === 15000 ? deadline.signal : timeout(ms));
  mock.method(Math, "random", () => 0);
  const fetch = mock.method(globalThis, "fetch", async () => new Response(new ReadableStream({
    pull() { setTimeout(() => deadline.abort(), 0); return new Promise(() => {}); },
    cancel() { return new Promise(() => {}); },
  }), { headers: { "Content-Type": "application/json" } }));
  await assert.rejects(sendIngestBatchWithRetry(device, token, events, {
    signal: outer.signal, allowed: async () => true, maxElapsedMs: 2000,
  }), (error) => error.kind === "action_required" && error.delivery === "unknown");
  assert.equal(fetch.mock.callCount(), 1);
});

test("a promptly rejected timed-out transport can retry with renewed permission", async () => {
  const deadline = new AbortController(), outer = new AbortController();
  const timeout = AbortSignal.timeout;
  let deadlines = 0, checks = 0;
  mock.method(AbortSignal, "timeout", (ms) => ms === 15000 && deadlines++ === 0 ? deadline.signal : timeout(ms));
  mock.method(Math, "random", () => 0);
  const fetch = mock.method(globalThis, "fetch", (_url, request) => {
    if (fetch.mock.callCount() > 0) return Promise.resolve(new Response('{"results":["duplicate"],"codes":[null]}',
      { headers: { "Content-Type": "application/json" } }));
    return new Promise((_resolve, reject) => {
      request.signal.addEventListener("abort", () => reject(new Error("synthetic")), { once: true });
      queueMicrotask(() => deadline.abort());
    });
  });
  const result = await sendIngestBatchWithRetry(device, token, events, {
    signal: outer.signal, allowed: async () => { checks++; return true; }, maxElapsedMs: 2000,
  });
  assert.deepEqual(result.results, ["duplicate"]);
  assert.equal(fetch.mock.callCount(), 2);
  assert.ok(checks >= 3);
});
