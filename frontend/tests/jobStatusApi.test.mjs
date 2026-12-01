import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { readJobStatus } from "../src/jobStatusApi.ts";

const valid = { scope: "unexpired_event_normalization", pending: 1, running: 2, done: 3, failed: 4,
  handler_registered: false };
afterEach(() => mock.restoreAll());

test("reads only the filtered owner status without caching", async () => {
  const controller = new AbortController();
  for (const handler_registered of [false, true]) {
    const value = { ...valid, handler_registered };
    const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => value }));
    assert.deepEqual(await readJobStatus(controller.signal), value);
    assert.equal(fetch.mock.calls[0].arguments[0], "/api/v1/jobs/status");
    assert.equal(fetch.mock.calls[0].arguments[1].cache, "no-store");
    assert.equal(fetch.mock.calls[0].arguments[1].credentials, "same-origin");
    assert.equal(fetch.mock.calls[0].arguments[1].signal, controller.signal);
    fetch.mock.restore();
  }
});

test("rejects unexpected scope, extra fields, invalid counts and failed requests", async () => {
  for (const value of [null, {}, { ...valid, scope: "all" }, { ...valid, extra: "synthetic" },
    { ...valid, pending: -1 }, { ...valid, running: 0.1 }, { ...valid, done: Number.MAX_SAFE_INTEGER + 1 },
    { ...valid, failed: null }, { ...valid, handler_registered: "false" }]) {
    const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => value }));
    await assert.rejects(readJobStatus());
    fetch.mock.restore();
  }
  mock.method(globalThis, "fetch", async () => ({ ok: false, status: 503 }));
  await assert.rejects(readJobStatus());
});
