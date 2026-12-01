import assert from "node:assert/strict";
import { test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { authorizeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { enqueue, snapshot, transaction } from "../../extensions/browser/core/queue/storage.ts";
import { enqueueObserved } from "../../extensions/browser/core/activity/enqueueObserved.ts";

const limits = { maxBytes: 4000, maxAgeMs: 1000 };
let counter = 0;
async function setup() {
  const db = await openQueue(indexedDB, `synthetic-guarded-${++counter}`);
  const epoch = await authorizeQueue(db, 100, limits, 0), controller = new AbortController();
  const revision = { signal: controller.signal }, fence = { valid: (candidate) => candidate === revision && !controller.signal.aborted };
  return { db, epoch, controller, revision, fence };
}
const item = { id: "synthetic", payload: "synthetic only" };

test("lifecycle change aborts an in-flight IndexedDB transaction and rolls back its writes", async () => {
  const f = await setup();
  await assert.rejects(transaction(f.db, 100, limits, async (store, meta) => {
    store.add({ ...item, created: 100, generation: crypto.randomUUID() });
    meta.overflow += 1;
    f.controller.abort();
  }, f.controller.signal));
  const result = await snapshot(f.db, 100, limits, f.epoch);
  assert.equal(result.items.length, 0);
  assert.equal(result.overflowTotal, 0);
  f.db.close();
});

test("guarded enqueue requires live revision, authorization and cancellation", async () => {
  const f = await setup(), signal = new AbortController().signal;
  const options = { signal, allowed: async () => true, revision: f.revision, fence: f.fence, limits, epoch: f.epoch,
    clock: () => 100, expiresAtMs: 600_100 };
  await assert.rejects(enqueueObserved(f.db, item, { ...options, allowed: async () => false }));
  assert.equal((await snapshot(f.db, 100, limits, f.epoch)).items.length, 0);
  assert.equal((await enqueueObserved(f.db, item, options)).status, "added");
  f.controller.abort();
  await assert.rejects(enqueueObserved(f.db, { ...item, id: "other" }, options));
  assert.deepEqual((await snapshot(f.db, 100, limits, f.epoch)).items.map((entry) => entry.id), ["synthetic"]);
  f.db.close();
});

test("an already aborted transaction never enqueues and later abort cannot undo a commit", async () => {
  const f = await setup(), stopped = new AbortController();
  stopped.abort();
  await assert.rejects(enqueue(f.db, item, 100, limits, f.epoch, stopped.signal));
  assert.equal((await snapshot(f.db, 100, limits, f.epoch)).items.length, 0);
  const signal = new AbortController();
  assert.equal((await enqueue(f.db, item, 100, limits, f.epoch, signal.signal)).status, "added");
  signal.abort();
  assert.equal((await snapshot(f.db, 100, limits, f.epoch)).items.length, 1);
  f.db.close();
});
