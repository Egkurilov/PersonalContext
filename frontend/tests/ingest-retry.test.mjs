import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { IngestError } from "../src/ingestClientError.ts";
import { sendIngestBatchWithRetry } from "../src/ingestRetry.ts";

const device = "22222222-2222-4222-8222-222222222222";
const token = "s".repeat(43);
const event = () => ({ device_id: device, event_id: "synthetic-id", payload: { title: "Synthetic" } });
const reply = (status, body, headers = {}) => new Response(JSON.stringify(body), {
  status, headers: { "Content-Type": "application/json", ...headers },
});
const options = (controller, allowed = async () => true) => ({ signal: controller.signal, allowed, maxElapsedMs: 5000 });
afterEach(() => mock.restoreAll());

test("retries the same snapshot with fresh permission and keeps per-item acknowledgement", async () => {
  mock.method(Math, "random", () => 0);
  const controller = new AbortController(), source = event(), bodies = [];
  let checks = 0;
  const fetch = mock.method(globalThis, "fetch", async (_url, request) => {
    bodies.push(request.body);
    source.payload.title = "Changed outside";
    return bodies.length === 1 ? reply(503, { error: "synthetic" }, { "Retry-After": "0" })
      : reply(200, { results: ["duplicate"], codes: [null] });
  });
  const result = await sendIngestBatchWithRetry(device, token, [source], options(controller, async () => { checks++; return true; }));
  assert.deepEqual(result, { results: ["duplicate"], codes: [null] });
  assert.equal(fetch.mock.callCount(), 2);
  assert.equal(bodies[0], bodies[1]);
  assert.equal(JSON.parse(bodies[1])[0].payload.title, "Synthetic");
  assert.ok(checks >= 3);
});

test("request timeout retries the unchanged batch with renewed authorization", async () => {
  mock.method(Math, "random", () => 0);
  const bodies = [];
  let checks = 0;
  const fetch = mock.method(globalThis, "fetch", async (_url, request) => {
    bodies.push(request.body);
    return bodies.length === 1 ? reply(408, { error: "request_timeout" })
      : reply(200, { results: ["accepted"], codes: [null] });
  });
  const result = await sendIngestBatchWithRetry(device, token, [event()], options(new AbortController(), async () => {
    checks++;
    return true;
  }));
  assert.deepEqual(result.results, ["accepted"]);
  assert.equal(fetch.mock.callCount(), 2);
  assert.equal(bodies[0], bodies[1]);
  assert.ok(checks >= 3);
});

test("policy withdrawal during backoff stops before another request", async () => {
  mock.method(Math, "random", () => 0);
  let allowed = true;
  const fetch = mock.method(globalThis, "fetch", async () => {
    allowed = false;
    return reply(503, { error: "synthetic" });
  });
  await assert.rejects(sendIngestBatchWithRetry(device, token, [event()], options(new AbortController(), async () => allowed)), (error) => {
    assert.ok(error instanceof IngestError);
    assert.equal(error.kind, "action_required");
    assert.equal(error.delivery, "unknown");
    return true;
  });
  assert.equal(fetch.mock.callCount(), 1);
});

test("a later pause cancels a wait and leaves the outcome unknown", async () => {
  const controller = new AbortController();
  const fetch = mock.method(globalThis, "fetch", async () => {
    setTimeout(() => controller.abort("synthetic-canary"), 20);
    return reply(503, { error: "synthetic" }, { "Retry-After": "1" });
  });
  await assert.rejects(sendIngestBatchWithRetry(device, token, [event()], options(controller)), (error) => {
    assert.equal(error.kind, "cancelled");
    assert.equal(error.delivery, "unknown");
    assert.equal("cause" in error, false);
    return true;
  });
  assert.equal(fetch.mock.callCount(), 1);
});

test("non-retryable response and invalid or excessive retry hints stop the cycle", async () => {
  for (const [status, value, kind] of [[403, "1", "action_required"], [503, "bad", "retryable"],
    [503, "99999999999999", "retryable"]]) {
    const fetch = mock.method(globalThis, "fetch", async () => reply(status, { error: "synthetic" }, { "Retry-After": value }));
    await assert.rejects(sendIngestBatchWithRetry(device, token, [event()], options(new AbortController())), (error) => {
      assert.equal(error.kind, kind);
      assert.equal(error.delivery, "unknown");
      return true;
    });
    assert.equal(fetch.mock.callCount(), 1);
    fetch.mock.restore();
  }
});

test("guard refusal or cancellation cannot send or leak the guard error", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => { throw new Error("must not run"); });
  const controller = new AbortController();
  await assert.rejects(sendIngestBatchWithRetry(device, token, [event()], options(controller, async () => {
    throw new Error("synthetic-canary");
  })), (error) => {
    assert.equal(error.kind, "action_required");
    assert.equal(error.delivery, "not_sent");
    assert.equal(JSON.stringify(error).includes("synthetic-canary"), false);
    return true;
  });
  const pending = new AbortController();
  const result = sendIngestBatchWithRetry(device, token, [event()], options(pending, () => new Promise(() => {})));
  queueMicrotask(() => pending.abort());
  await assert.rejects(result, (error) => error.kind === "cancelled" && error.delivery === "not_sent");
  assert.equal(fetch.mock.callCount(), 0);
});
