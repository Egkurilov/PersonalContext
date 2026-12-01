import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { sendIngestBatch } from "../src/ingestClient.ts";

const device = "22222222-2222-4222-8222-222222222222";
const token = "s".repeat(43);
const events = [{ device_id: device, kind: "web_visit" }];
const response = (value, status = 200) => new Response(JSON.stringify(value), {
  status, headers: { "Content-Type": "application/json" },
});
afterEach(() => mock.restoreAll());

test("posts once to same origin with scoped bearer and validates ordered acknowledgement", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => response({ results: ["accepted"], codes: [null] }));
  assert.deepEqual(await sendIngestBatch(device, token, events), { results: ["accepted"], codes: [null] });
  assert.equal(fetch.mock.callCount(), 1);
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, "/api/v1/ingest/batch");
  assert.equal(options.headers.Authorization, `Bearer ${token}`);
  assert.equal(options.headers["X-Device-Id"], device);
  assert.equal(options.credentials, "omit");
  assert.equal(options.redirect, "error");
  assert.equal(options.cache, "no-store");
  assert.deepEqual(JSON.parse(options.body), events);
});

test("malformed or mismatched acknowledgements never count as a commit", async () => {
  for (const body of [null, {}, { results: ["accepted"], codes: [] },
    { results: ["accepted"], codes: ["not_committed"] },
    { results: ["rejected"], codes: [null] }, { results: ["conflict"], codes: ["not_permitted"] },
    { results: ["duplicate"], codes: [null], extra: "synthetic" },
    { results: ["accepted", "accepted"], codes: [null, null] }]) {
    const fetch = mock.method(globalThis, "fetch", async () => response(body));
    await assert.rejects(sendIngestBatch(device, token, events), { message: "ingest unavailable" });
    assert.equal(fetch.mock.callCount(), 1);
    fetch.mock.restore();
  }
});

test("preserves conflict and all rejection codes without treating them as acknowledgements", async () => {
  const body = { results: ["conflict", "rejected", "rejected", "rejected"],
    codes: ["identity_conflict", "invalid_event", "not_permitted", "not_committed"] };
  const fetch = mock.method(globalThis, "fetch", async () => response(body));
  assert.deepEqual(await sendIngestBatch(device, token, Array(4).fill(events[0])), body);
  assert.equal(fetch.mock.callCount(), 1);
});

test("transport errors and invalid inputs do not leak data or retry", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => response({ error: "synthetic-canary" }, 503));
  await assert.rejects(sendIngestBatch(device, token, events), { message: "ingest unavailable" });
  assert.equal(fetch.mock.callCount(), 1);
  for (const [id, secret, batch] of [["bad", token, events], [device, "bad", events], [device, token, []],
    [device, token, Array(101).fill(events[0])], [device, token, [{ device_id: "wrong" }]],
    [device, token, [{ device_id: device, text: "я".repeat(600000) }]]]) {
    await assert.rejects(sendIngestBatch(id, secret, batch), { message: "ingest unavailable" });
  }
  assert.equal(fetch.mock.callCount(), 1);
});

test("pre-aborted requests, bad response encoding and oversized responses fail closed", async () => {
  const controller = new AbortController();
  controller.abort();
  const fetch = mock.method(globalThis, "fetch", async () => response({ results: ["accepted"], codes: [null] }));
  await assert.rejects(sendIngestBatch(device, token, events, controller.signal), { message: "ingest unavailable" });
  assert.equal(fetch.mock.callCount(), 0);
  fetch.mock.restore();
  for (const body of [new Uint8Array([0xff]), "x".repeat(16385)]) {
    const request = mock.method(globalThis, "fetch", async () => new Response(body, {
      headers: { "Content-Type": "application/json" },
    }));
    await assert.rejects(sendIngestBatch(device, token, events), { message: "ingest unavailable" });
    assert.equal(request.mock.callCount(), 1);
    request.mock.restore();
  }
});
