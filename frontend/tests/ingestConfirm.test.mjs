import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { confirmIngestBatch } from "../src/ingestConfirm.ts";

const device = "22222222-2222-4222-8222-222222222222", token = "s".repeat(43);
const events = [{ device_id: device, event_id: "synthetic", payload: {} }];
const signal = () => new AbortController().signal;
const reply = (value, status = 200) => new Response(JSON.stringify(value),
  { status, headers: { "Content-Type": "application/json" } });
afterEach(() => mock.restoreAll());

test("confirmation returns only validated positive matches over loopback", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => reply({ confirmed: [true] }));
  assert.deepEqual(await confirmIngestBatch(device, token, events, signal()), { confirmed: [true] });
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, "http://127.0.0.1:17890/api/v1/ingest/confirm");
  assert.equal(options.credentials, "omit");
  assert.equal(options.redirect, "error");
  assert.equal(options.cache, "no-store");
  assert.deepEqual(JSON.parse(options.body), events);
});

test("false is unknown; malformed, extra, or mismatched responses fail closed", async () => {
  for (const value of [{ confirmed: [false] }, { confirmed: [1] }, { confirmed: [] },
    { confirmed: [true, false] }, { confirmed: [true], extra: "synthetic" }, {}, null]) {
    const fetch = mock.method(globalThis, "fetch", async () => reply(value));
    if (value?.confirmed?.[0] === false) {
      assert.deepEqual(await confirmIngestBatch(device, token, events, signal()), { confirmed: [false] });
    } else await assert.rejects(confirmIngestBatch(device, token, events, signal()), { message: "Confirmation unavailable" });
    fetch.mock.restore();
  }
});

test("invalid inputs, errors and oversized responses never disclose payload", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => new Response("x".repeat(16385),
    { headers: { "Content-Type": "application/json" } }));
  for (const [id, secret, batch] of [["bad", token, events], [device, "bad", events], [device, token, []],
    [device, token, Array(101).fill(events[0])], [device, token, [{ device_id: "wrong" }]]]) {
    await assert.rejects(confirmIngestBatch(id, secret, batch, signal()), { message: "Confirmation unavailable" });
  }
  assert.equal(fetch.mock.callCount(), 0);
  await assert.rejects(confirmIngestBatch(device, token, events, signal()), { message: "Confirmation unavailable" });
  assert.equal(fetch.mock.callCount(), 1);
});

test("aborted transport retains its slot until the underlying request settles", async () => {
  const deferred = Promise.withResolvers(), controller = new AbortController();
  let attempts = 0;
  const fetch = mock.method(globalThis, "fetch", async () => ++attempts === 1 ? deferred.promise : reply({ confirmed: [true] }));
  const first = confirmIngestBatch(device, token, events, controller.signal);
  await new Promise((resolve) => setImmediate(resolve));
  controller.abort();
  await assert.rejects(first, { message: "Confirmation unavailable" });
  await assert.rejects(confirmIngestBatch(device, token, events, signal()), { message: "Confirmation unavailable" });
  assert.equal(fetch.mock.callCount(), 1);
  deferred.resolve(reply({ confirmed: [true] }));
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(await confirmIngestBatch(device, token, events, signal()), { confirmed: [true] });
  assert.equal(fetch.mock.callCount(), 2);
});
