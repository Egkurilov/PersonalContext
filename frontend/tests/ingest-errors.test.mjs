import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { IngestError } from "../src/ingestClientError.ts";
import { sendIngestBatch } from "../src/ingestClient.ts";

const device = "22222222-2222-4222-8222-222222222222";
const token = "s".repeat(43);
const events = [{ device_id: device, kind: "web_visit" }];
afterEach(() => mock.restoreAll());

async function failure(fetchResponse, signal) {
  const fetch = mock.method(globalThis, "fetch", async () => {
    if (fetchResponse instanceof Error) throw fetchResponse;
    return fetchResponse;
  });
  let caught;
  try { await sendIngestBatch(device, token, events, signal); }
  catch (error) { caught = error; }
  assert.ok(caught instanceof IngestError);
  assert.equal(fetch.mock.callCount(), signal?.aborted ? 0 : 1);
  fetch.mock.restore();
  assert.equal(caught.message, "ingest unavailable");
  assert.equal(JSON.stringify(caught).includes("synthetic-canary"), false);
  assert.equal(JSON.stringify(caught).includes(token), false);
  assert.equal("cause" in caught, false);
  return caught;
}

test("server overload exposes a bounded delay without echoing response content", async () => {
  const error = await failure(new Response("synthetic-canary", { status: 503, headers: { "Retry-After": "1" } }));
  assert.equal(error.kind, "retryable");
  assert.equal(error.status, 503);
  assert.equal(error.delivery, "unknown");
  assert.deepEqual(error.retryAfter, { kind: "delay", seconds: 1 });
});

test("HTTP 408, 429 and 5xx are retryable, other 4xx need action", async () => {
  for (const status of [408, 429, 500, 502, 503, 504]) {
    const error = await failure(new Response(null, { status }));
    assert.equal(error.kind, "retryable");
    assert.deepEqual(error.retryAfter, { kind: "none" });
  }
  for (const status of [400, 401, 403, 413]) {
    const error = await failure(new Response(null, { status, headers: { "Retry-After": "2" } }));
    assert.equal(error.kind, "action_required");
    assert.equal(error.status, status);
    assert.equal(error.delivery, "unknown");
    assert.deepEqual(error.retryAfter, { kind: "none" });
  }
});

test("Retry-After preserves valid seconds or HTTP dates and flags bad values", async () => {
  const values = [["0", { kind: "delay", seconds: 0 }], ["86400", { kind: "delay", seconds: 86400 }],
    ["Wed, 21 Oct 2015 07:28:00 GMT", { kind: "date", atMs: 1445412480000 }],
    ["-1", { kind: "invalid" }], ["1.5", { kind: "invalid" }], ["99999999999999999999", { kind: "invalid" }],
    ["Wed, 21 Oct 2015 07:28:00 GMT, 1", { kind: "invalid" }], ["synthetic-canary", { kind: "invalid" }]];
  for (const [value, expected] of values) {
    const error = await failure(new Response(null, { status: 503, headers: { "Retry-After": value } }));
    assert.deepEqual(error.retryAfter, expected);
  }
});

test("network failure, bad acknowledgements and cancellation never imply a commit", async () => {
  const network = await failure(new Error("synthetic-canary"));
  assert.equal(network.kind, "retryable");
  assert.equal(network.delivery, "unknown");
  assert.equal(network.status, null);
  const bad = await failure(new Response('{"results":["accepted"],"codes":[]} ', {
    status: 200, headers: { "Content-Type": "application/json" },
  }));
  assert.equal(bad.kind, "protocol");
  assert.equal(bad.delivery, "unknown");
  const controller = new AbortController();
  controller.abort("synthetic-canary");
  const cancelled = await failure(new Response(null, { status: 503 }), controller.signal);
  assert.equal(cancelled.kind, "cancelled");
  assert.equal(cancelled.delivery, "not_sent");
});

test("local validation failures do not send or expose inputs", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => { throw new Error("must not run"); });
  await assert.rejects(sendIngestBatch("synthetic-canary", token, events), (error) => {
    assert.ok(error instanceof IngestError);
    assert.equal(error.kind, "invalid");
    assert.equal(error.delivery, "not_sent");
    assert.equal(JSON.stringify(error).includes("synthetic-canary"), false);
    return true;
  });
  assert.equal(fetch.mock.callCount(), 0);
});

test("error response body is cancelled and never read", async () => {
  let cancelled = false;
  const body = new ReadableStream({ cancel() { cancelled = true; } });
  const error = await failure(new Response(body, { status: 503 }));
  assert.equal(error.kind, "retryable");
  assert.equal(cancelled, true);
});

test("cancellation and timeout after dispatch keep the delivery outcome unknown", async () => {
  for (const isTimeout of [false, true]) {
    const controller = new AbortController();
    if (isTimeout) mock.method(AbortSignal, "timeout", () => controller.signal);
    const fetch = mock.method(globalThis, "fetch", async (_url, options) => new Promise((_resolve, reject) => {
      options.signal.addEventListener("abort", () => reject(new Error("synthetic-canary")), { once: true });
      queueMicrotask(() => controller.abort());
    }));
    await assert.rejects(sendIngestBatch(device, token, events, isTimeout ? undefined : controller.signal), (error) => {
      assert.ok(error instanceof IngestError);
      assert.equal(error.kind, isTimeout ? "retryable" : "cancelled");
      assert.equal(error.delivery, "unknown");
      assert.equal("cause" in error, false);
      return true;
    });
    assert.equal(fetch.mock.callCount(), 1);
    mock.restoreAll();
  }
});
