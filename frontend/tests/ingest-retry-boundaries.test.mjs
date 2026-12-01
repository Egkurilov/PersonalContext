import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { sendIngestBatchWithRetry } from "../src/ingestRetry.ts";

const device = "22222222-2222-4222-8222-222222222222";
const token = "s".repeat(43);
const event = { device_id: device, event_id: "synthetic-id" };
const opts = () => ({ signal: new AbortController().signal, allowed: async () => true, maxElapsedMs: 5000 });
afterEach(() => mock.restoreAll());

test("denied consent prevents inspecting the batch as well as sending it", async () => {
  let inspected = false;
  const events = new Proxy([event], { get(target, key, receiver) {
    inspected = true;
    return Reflect.get(target, key, receiver);
  } });
  const fetch = mock.method(globalThis, "fetch", async () => { throw new Error("must not run"); });
  await assert.rejects(sendIngestBatchWithRetry(device, token, events, { ...opts(), allowed: async () => false }),
    (error) => error.kind === "action_required" && error.delivery === "not_sent");
  assert.equal(inspected, false);
  assert.equal(fetch.mock.callCount(), 0);
});

test("pause racing with initial permission prevents inspecting the batch", async () => {
  let inspected = false;
  const events = new Proxy([event], { get(target, key, receiver) {
    inspected = true;
    return Reflect.get(target, key, receiver);
  } });
  const controller = new AbortController();
  const fetch = mock.method(globalThis, "fetch", async () => { throw new Error("must not run"); });
  const allowed = () => new Promise((resolve) => {
    resolve(true);
    queueMicrotask(() => controller.abort());
  });
  await assert.rejects(sendIngestBatchWithRetry(device, token, events, { ...opts(), signal: controller.signal, allowed }),
    (error) => error.kind === "cancelled" && error.delivery === "not_sent");
  assert.equal(inspected, false);
  assert.equal(fetch.mock.callCount(), 0);
});

test("malformed options and serialization failures never send or leak exceptions", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => { throw new Error("must not run"); });
  const invalid = { ...opts(), get maxAttempts() { throw new Error("synthetic-canary"); } };
  await assert.rejects(sendIngestBatchWithRetry(device, token, [event], invalid), (error) => {
    assert.equal(error.kind, "invalid");
    assert.equal(error.delivery, "not_sent");
    assert.equal(JSON.stringify(error).includes("synthetic-canary"), false);
    return true;
  });
  const item = { device_id: device, toJSON() { throw new Error("synthetic-canary"); } };
  await assert.rejects(sendIngestBatchWithRetry(device, token, [item], opts()), (error) => {
    assert.equal(error.kind, "invalid");
    assert.equal(error.delivery, "not_sent");
    assert.equal(JSON.stringify(error).includes("synthetic-canary"), false);
    return true;
  });
  assert.equal(fetch.mock.callCount(), 0);
});

test("observed wall-clock jump prevents another send", async () => {
  const base = Date.now();
  let shifted = false;
  mock.method(Date, "now", () => base + (shifted ? 100000 : 0));
  const fetch = mock.method(globalThis, "fetch", async () => {
    shifted = true;
    return new Response(null, { status: 503, headers: { "Retry-After": "1" } });
  });
  await assert.rejects(sendIngestBatchWithRetry(device, token, [event], opts()), (error) => {
    assert.equal(error.kind, "action_required");
    assert.equal(error.delivery, "unknown");
    return true;
  });
  assert.equal(fetch.mock.callCount(), 1);
});

test("attempt limit does not fabricate an acknowledgement or start a retry", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => new Response(null, { status: 503 }));
  await assert.rejects(sendIngestBatchWithRetry(device, token, [event], { ...opts(), maxAttempts: 1 }), (error) => {
    assert.equal(error.kind, "retryable");
    assert.equal(error.delivery, "unknown");
    return true;
  });
  assert.equal(fetch.mock.callCount(), 1);
});

test("a stalled permission check is bounded and does not send", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => { throw new Error("must not run"); });
  await assert.rejects(sendIngestBatchWithRetry(device, token, [event], {
    ...opts(), maxElapsedMs: 1000, allowed: () => new Promise(() => {}),
  }), (error) => error.kind === "retryable" && error.delivery === "not_sent");
  assert.equal(fetch.mock.callCount(), 0);
});

test("malformed success remains unknown and is not retried automatically", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => new Response('{"results":["accepted"],"codes":[]}', {
    status: 200, headers: { "Content-Type": "application/json" },
  }));
  await assert.rejects(sendIngestBatchWithRetry(device, token, [event], opts()),
    (error) => error.kind === "protocol" && error.delivery === "unknown");
  assert.equal(fetch.mock.callCount(), 1);
});

test("an unresponsive transport cannot block cancellation or trigger another send", async () => {
  const controller = new AbortController();
  const fetch = mock.method(globalThis, "fetch", () => {
    queueMicrotask(() => controller.abort());
    return new Promise(() => {});
  });
  await assert.rejects(sendIngestBatchWithRetry(device, token, [event], { ...opts(), signal: controller.signal }),
    (error) => error.kind === "cancelled" && error.delivery === "unknown");
  assert.equal(fetch.mock.callCount(), 1);
});
