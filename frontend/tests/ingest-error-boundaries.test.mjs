import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { IngestError } from "../src/ingestClientError.ts";
import { sendIngestBatch } from "../src/ingestClient.ts";

const device = "22222222-2222-4222-8222-222222222222";
const token = "s".repeat(43);
const events = [{ device_id: device, kind: "web_visit" }];
afterEach(() => mock.restoreAll());

function forged() {
  const error = new IngestError("cancelled", "not_sent");
  error.privateValue = "synthetic-canary";
  return error;
}

test("an input getter cannot inject a trusted client error or leak its payload", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => { throw new Error("must not run"); });
  const item = { get device_id() { throw forged(); } };
  await assert.rejects(sendIngestBatch(device, token, [item]), (error) => {
    assert.equal(error.kind, "invalid");
    assert.equal(error.delivery, "not_sent");
    assert.equal(JSON.stringify(error).includes("synthetic-canary"), false);
    return true;
  });
  assert.equal(fetch.mock.callCount(), 0);
});

test("a failed fetch cannot inject a trusted client error or leak its payload", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => { throw forged(); });
  await assert.rejects(sendIngestBatch(device, token, events), (error) => {
    assert.equal(error.kind, "retryable");
    assert.equal(error.delivery, "unknown");
    assert.equal(JSON.stringify(error).includes("synthetic-canary"), false);
    return true;
  });
  assert.equal(fetch.mock.callCount(), 1);
});
