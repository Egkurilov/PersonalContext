import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { readRetentionStatus } from "../src/retentionStatusApi.ts";

afterEach(() => mock.restoreAll());

test("reads only recognized owner status snapshots without caching", async () => {
  for (const state of ["unconfigured", "deferred", "scheduled"]) {
    const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => ({ state }) }));
    assert.equal(await readRetentionStatus(), state);
    const [url, options] = fetch.mock.calls[0].arguments;
    assert.equal(url, "/api/v1/privacy/retention/status");
    assert.equal(options.cache, "no-store");
    assert.equal(options.credentials, "same-origin");
    fetch.mock.restore();
  }
});

test("rejects malformed, unexpected or unavailable states", async () => {
  for (const value of [null, {}, [], { state: "unknown" }, { state: "scheduled", extra: "synthetic" }]) {
    const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => value }));
    await assert.rejects(readRetentionStatus());
    fetch.mock.restore();
  }
  mock.method(globalThis, "fetch", async () => ({ ok: false, status: 503 }));
  await assert.rejects(readRetentionStatus());
});
