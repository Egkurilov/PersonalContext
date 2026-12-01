import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";

import { readDeletionCapacity } from "../src/deletionCapacityApi.ts";

afterEach(() => mock.restoreAll());

test("a stalled capacity request times out and cannot accumulate overlapping reads", async () => {
  const controller = new AbortController();
  mock.method(AbortSignal, "timeout", () => controller.signal);
  let release;
  const fetch = mock.method(globalThis, "fetch", () => new Promise(resolve => { release = resolve; }));
  const first = readDeletionCapacity();
  await new Promise(resolve => setImmediate(resolve));
  controller.abort();
  await assert.rejects(first);
  await assert.rejects(readDeletionCapacity());
  assert.equal(fetch.mock.callCount(), 1);
  release({ ok: true, json: async () => ({ state: "available", remaining: 1 }) });
  await new Promise(resolve => setImmediate(resolve));
  mock.restoreAll();
  const retry = mock.method(globalThis, "fetch", async () => ({ ok: true,
    json: async () => ({ state: "full", remaining: 0 }) }));
  assert.deepEqual(await readDeletionCapacity(), { state: "full", remaining: 0 });
  assert.equal(retry.mock.callCount(), 1);
});

test("a stalled response body is bounded even when it ignores cancellation", async () => {
  const controller = new AbortController();
  mock.method(AbortSignal, "timeout", () => controller.signal);
  let release;
  const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true,
    json: () => new Promise(resolve => { release = resolve; }) }));
  const first = readDeletionCapacity();
  await new Promise(resolve => setImmediate(resolve));
  controller.abort();
  await assert.rejects(first);
  await assert.rejects(readDeletionCapacity());
  assert.equal(fetch.mock.callCount(), 1);
  release({ state: "available", remaining: 1 });
  await new Promise(resolve => setImmediate(resolve));
});
