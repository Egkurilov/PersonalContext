import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { sendIngestBatch } from "../src/ingestClient.ts";
import { sendIngestBatchWithRetry } from "../src/ingestRetry.ts";

const device = "22222222-2222-4222-8222-222222222222";
const token = "s".repeat(43);
const events = [{ device_id: device, event_id: "synthetic", payload: {} }];
const reply = () => new Response(JSON.stringify({ results: ["accepted"], codes: [null] }),
  { status: 200, headers: { "Content-Type": "application/json" } });
afterEach(() => mock.restoreAll());

test("extension target sends only to fixed loopback endpoint", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => reply());
  await sendIngestBatch(device, token, events, undefined, "extension-loopback");
  assert.equal(fetch.mock.calls[0].arguments[0], "http://127.0.0.1:17890/api/v1/ingest/batch");
  await assert.rejects(sendIngestBatch(device, token, events, undefined, "https://example.invalid"));
  assert.equal(fetch.mock.callCount(), 1);
});

test("retry passes fixed target and still checks authorization", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => reply());
  let checks = 0;
  const options = { signal: new AbortController().signal, allowed: async () => { checks++; return true; },
    target: "extension-loopback" };
  await sendIngestBatchWithRetry(device, token, events, options);
  assert.equal(fetch.mock.calls[0].arguments[0], "http://127.0.0.1:17890/api/v1/ingest/batch");
  assert.ok(checks >= 2);
  await assert.rejects(sendIngestBatchWithRetry(device, token, events, { ...options, target: "https://example.invalid" }));
  assert.equal(fetch.mock.callCount(), 1);
});
