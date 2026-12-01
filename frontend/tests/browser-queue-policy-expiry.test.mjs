import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { indexedDB, IDBObjectStore } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { authorizeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { enqueueObserved } from "../../extensions/browser/core/activity/enqueueObserved.ts";

let counter = 0;
const limits = { maxBytes: 4000, maxAgeMs: 1000 }, input = { id: "synthetic", payload: "synthetic only" };
async function setup() {
  const db = await openQueue(indexedDB, `synthetic-policy-expiry-${++counter}`);
  const epoch = await authorizeQueue(db, 100, limits, 0), controller = new AbortController();
  const revision = { signal: controller.signal }, fence = { valid: (candidate) => candidate === revision };
  const state = { now: 100 };
  const options = { signal: new AbortController().signal, allowed: async () => true, revision, fence, limits, epoch,
    clock: () => state.now, expiresAtMs: 600_100 };
  return { db, epoch, state, options };
}
afterEach(() => mock.restoreAll());

test("a live policy permits guarded enqueue with fresh monotonic wall observations", async () => {
  const f = await setup();
  assert.equal((await enqueueObserved(f.db, input, f.options)).status, "added");
  assert.equal((await snapshot(f.db, 100, limits, f.epoch)).items.length, 1);
  f.db.close();
});

test("expired, invalid and missing policy expiry reject before authorization or queue writes", async () => {
  const f = await setup();
  let checks = 0, reads = 0;
  const protectedInput = { get id() { reads++; return "synthetic"; }, get payload() { reads++; return "synthetic only"; } };
  for (const expiry of [0, 100, -1, NaN, Infinity, undefined, "200"]) {
    await assert.rejects(enqueueObserved(f.db, protectedInput, { ...f.options, expiresAtMs: expiry,
      allowed: async () => { checks++; return true; } }));
  }
  assert.equal(checks, 0);
  assert.equal(reads, 0);
  assert.equal((await snapshot(f.db, 100, limits, f.epoch)).items.length, 0);
  f.db.close();
});

test("expiry or observed clock rollback during authorization prevents enqueue", async () => {
  for (const next of [99, 600_100]) {
    const f = await setup();
    await assert.rejects(enqueueObserved(f.db, input, { ...f.options, allowed: async () => { f.state.now = next; return true; } }));
    assert.equal((await snapshot(f.db, 100, limits, f.epoch)).items.length, 0);
    f.db.close();
  }
});

test("expiry or observed clock rollback during the transaction rolls back item and metadata", async () => {
  for (const next of [99, 600_100]) {
    const f = await setup(), original = IDBObjectStore.prototype.add;
    mock.method(IDBObjectStore.prototype, "add", function (...args) {
      const request = original.apply(this, args);
      if (this.name === "items") f.state.now = next;
      return request;
    });
    await assert.rejects(enqueueObserved(f.db, input, f.options));
    assert.equal((await snapshot(f.db, 100, limits, f.epoch)).items.length, 0);
    f.db.close(); mock.restoreAll();
  }
});

test("queue receives the authorized snapshot even if caller mutates input during transaction", async () => {
  const f = await setup(), value = { id: "synthetic", payload: "synthetic-safe" }, original = IDBObjectStore.prototype.get;
  mock.method(IDBObjectStore.prototype, "get", function (...args) {
    if (this.name === "meta") value.payload = "synthetic-changed";
    return original.apply(this, args);
  });
  assert.equal((await enqueueObserved(f.db, value, f.options)).status, "added");
  assert.equal((await snapshot(f.db, 100, limits, f.epoch)).items[0].payload, "synthetic-safe");
  f.db.close();
});

test("caller cannot replace the original lifecycle fence while authorization is pending", async () => {
  const f = await setup();
  let valid = true;
  f.options.fence = { valid: () => valid };
  f.options.allowed = async () => { valid = false; f.options.fence = { valid: () => true }; return true; };
  await assert.rejects(enqueueObserved(f.db, input, f.options));
  assert.equal((await snapshot(f.db, 100, limits, f.epoch)).items.length, 0);
  f.db.close();
});
