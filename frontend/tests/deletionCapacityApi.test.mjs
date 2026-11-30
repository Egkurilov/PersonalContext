import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";

import { readDeletionCapacity } from "../src/deletionCapacityApi.ts";

afterEach(() => mock.restoreAll());

test("reads valid owner capacity states without caching", async () => {
  for (const value of [{ state: "unconfigured", remaining: null }, { state: "available", remaining: 7 },
    { state: "full", remaining: 0 }]) {
    const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => value }));
    assert.deepEqual(await readDeletionCapacity(), value);
    assert.equal(fetch.mock.calls[0].arguments[0], "/api/v1/privacy/deletion-journal/capacity");
    assert.equal(fetch.mock.calls[0].arguments[1].cache, "no-store");
    fetch.mock.restore();
  }
});

test("rejects malformed, inconsistent or unavailable status", async () => {
  for (const value of [null, {}, { state: "full", remaining: 1 }, { state: "available", remaining: 0 },
    { state: "available", remaining: 1.5 }, { state: "available", remaining: 1_000_001 },
    { state: "unconfigured", remaining: 0 }, { state: "full", remaining: 0, extra: true }]) {
    const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => value }));
    await assert.rejects(readDeletionCapacity());
    fetch.mock.restore();
  }
  mock.method(globalThis, "fetch", async () => ({ ok: false, status: 503 }));
  await assert.rejects(readDeletionCapacity());
});
