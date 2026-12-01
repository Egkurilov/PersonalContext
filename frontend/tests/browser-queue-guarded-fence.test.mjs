import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { indexedDB, IDBObjectStore } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { authorizeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { startLifecycleFence } from "../../extensions/browser/core/activity/lifecycle.ts";
import { enqueueObserved } from "../../extensions/browser/core/activity/enqueueObserved.ts";

const event = () => {
  const listeners = new Set();
  return { addListener: (fn) => listeners.add(fn), removeListener: (fn) => listeners.delete(fn),
    fire: () => { for (const fn of listeners) fn(); } };
};
const limits = { maxBytes: 4000, maxAgeMs: 1000 };
let counter = 0;
async function setup() {
  const changed = event(), controller = new AbortController();
  const browser = { tabs: { onActivated: event(), onUpdated: changed, onRemoved: event(), onReplaced: event() },
    windows: { onFocusChanged: event() }, idle: { onStateChanged: event() },
    permissions: { onRemoved: event(), contains: async () => true }, runtime: { onSuspend: event() } };
  const allowed = async () => true, fence = await startLifecycleFence(browser, controller.signal, allowed);
  const db = await openQueue(indexedDB, `synthetic-guarded-fence-${++counter}`);
  const epoch = await authorizeQueue(db, 100, limits, 0), revision = fence.snapshot();
  return { changed, controller, fence, db, epoch, revision, allowed };
}
afterEach(() => mock.restoreAll());

test("lifecycle event during add aborts the complete guarded queue transaction", async () => {
  const f = await setup(), original = IDBObjectStore.prototype.add;
  await enqueue(f.db, { id: "old", payload: "a".repeat(2500) }, 100, limits, f.epoch);
  mock.method(IDBObjectStore.prototype, "add", function (...args) {
    const request = original.apply(this, args);
    if (this.name === "items") f.changed.fire();
    return request;
  });
  const options = { signal: f.controller.signal, allowed: f.allowed, revision: f.revision, fence: f.fence, limits, epoch: f.epoch,
    clock: () => 100, expiresAtMs: 600_100 };
  await assert.rejects(enqueueObserved(f.db, { id: "synthetic", payload: "b".repeat(2500) }, options));
  const result = await snapshot(f.db, 100, limits, f.epoch);
  assert.deepEqual(result.items.map((item) => item.id), ["old"]);
  assert.equal(result.overflowTotal, 0);
  assert.equal(f.revision.signal.aborted, true);
  f.fence.dispose(); f.db.close();
});

test("lifecycle change after a committed enqueue does not imply retroactive deletion", async () => {
  const f = await setup();
  const options = { signal: f.controller.signal, allowed: f.allowed, revision: f.revision, fence: f.fence, limits, epoch: f.epoch,
    clock: () => 100, expiresAtMs: 600_100 };
  assert.equal((await enqueueObserved(f.db, { id: "synthetic", payload: "synthetic only" }, options)).status, "added");
  f.changed.fire();
  assert.equal(f.fence.valid(f.revision), false);
  assert.equal((await snapshot(f.db, 100, limits, f.epoch)).items.length, 1);
  f.fence.dispose(); f.db.close();
});

test("lifecycle change during a delayed permission check prevents the queue transaction", async () => {
  const f = await setup();
  let release, entered;
  const started = new Promise((resolve) => { entered = resolve; });
  const allowed = async () => { entered(); return await new Promise((resolve) => { release = resolve; }); };
  const options = { signal: f.controller.signal, allowed, revision: f.revision, fence: f.fence, limits, epoch: f.epoch,
    clock: () => 100, expiresAtMs: 600_100 };
  const pending = enqueueObserved(f.db, { id: "synthetic", payload: "synthetic only" }, options);
  await started;
  f.changed.fire();
  await assert.rejects(pending);
  release(true);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal((await snapshot(f.db, 100, limits, f.epoch)).items.length, 0);
  f.fence.dispose(); f.db.close();
});
