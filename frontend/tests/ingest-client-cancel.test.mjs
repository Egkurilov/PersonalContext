import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { sendIngestBatch } from "../src/ingestClient.ts";

const device = "22222222-2222-4222-8222-222222222222";
const token = "s".repeat(43);
const events = [{ device_id: device, kind: "web_visit" }];
afterEach(() => mock.restoreAll());

async function cancelled(promise) {
  const actual = promise.then(() => "success", (error) => [error.kind, error.delivery]);
  const result = await Promise.race([actual, new Promise((resolve) => setTimeout(() => resolve("stalled"), 300))]);
  assert.deepEqual(result, ["cancelled", "unknown"]);
}

test("caller cancellation settles even if fetch ignores abort", async () => {
  const controller = new AbortController();
  const fetch = mock.method(globalThis, "fetch", () => new Promise(() => {}));
  const result = sendIngestBatch(device, token, events, controller.signal);
  controller.abort();
  await cancelled(result);
  assert.equal(fetch.mock.callCount(), 1);
});

test("a late response after cancellation has its unread body cancelled", async () => {
  const controller = new AbortController();
  let resolveFetch, cancelCalls = 0;
  mock.method(globalThis, "fetch", () => new Promise((resolve) => { resolveFetch = resolve; }));
  const result = sendIngestBatch(device, token, events, controller.signal);
  controller.abort();
  await cancelled(result);
  resolveFetch(new Response(new ReadableStream({ cancel() { cancelCalls++; } })));
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(cancelCalls, 1);
});

test("internal deadline settles a stalled transport with unknown delivery", async () => {
  const deadline = new AbortController();
  mock.method(AbortSignal, "timeout", () => deadline.signal);
  mock.method(globalThis, "fetch", () => new Promise(() => {}));
  const result = sendIngestBatch(device, token, events);
  deadline.abort();
  await assert.rejects(result, (error) => error.kind === "action_required" && error.delivery === "unknown");
});

test("caller cancellation settles and requests stream cancellation even when reads stall", async () => {
  const controller = new AbortController();
  let reading;
  const started = new Promise((resolve) => { reading = resolve; });
  let cancelCalls = 0;
  const stream = new ReadableStream({
    pull() { reading(); return new Promise(() => {}); },
    cancel() { cancelCalls++; return new Promise(() => {}); },
  });
  mock.method(globalThis, "fetch", async () => new Response(stream, { headers: { "Content-Type": "application/json" } }));
  const result = sendIngestBatch(device, token, events, controller.signal);
  await started;
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(stream.locked, true);
  controller.abort();
  await cancelled(result);
  assert.equal(cancelCalls, 1);
});

test("an oversized response fails without waiting for a stalled stream cancel", async () => {
  let cancelCalls = 0;
  const stream = new ReadableStream({
    start(controller) { controller.enqueue(new Uint8Array(16385)); },
    cancel() { cancelCalls++; return new Promise(() => {}); },
  });
  mock.method(globalThis, "fetch", async () => new Response(stream, { headers: { "Content-Type": "application/json" } }));
  await assert.rejects(sendIngestBatch(device, token, events),
    (error) => error.kind === "protocol" && error.delivery === "unknown");
  assert.equal(cancelCalls, 1);
});
