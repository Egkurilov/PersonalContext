import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { authorizeQueue, revokeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { claimDelivery } from "../../extensions/browser/core/queue/claim.ts";
import { pendingBatch } from "../../extensions/browser/core/queue/pending.ts";

const options = { maxBytes: 4000, maxAgeMs: 1000 };
let counter = 0;
const open = async () => {
  const db = await openQueue(indexedDB, `synthetic-pending-race-${++counter}`);
  const epoch = await authorizeQueue(db, 100, options, 0);
  await enqueue(db, { id: "event-a", payload: "synthetic" }, 100, options, epoch);
  return { db, epoch, sent: (await snapshot(db, 100, options, epoch)).items };
};
afterEach(() => mock.restoreAll());

test("revocation while hashing prevents a new claim", async () => {
  const { db, epoch, sent } = await open();
  const digest = crypto.subtle.digest.bind(crypto.subtle);
  mock.method(crypto.subtle, "digest", async (...args) => { await revokeQueue(db); return digest(...args); });
  await assert.rejects(claimDelivery(db, sent, 100, options, epoch, () => 100));
  const fresh = await authorizeQueue(db, 100, options, 1);
  assert.equal((await snapshot(db, 100, options, fresh)).items.length, 0);
  db.close();
});

test("revocation while hashing prevents returning a pending batch", async () => {
  const { db, epoch, sent } = await open();
  await claimDelivery(db, sent, 100, options, epoch, () => 100);
  const digest = crypto.subtle.digest.bind(crypto.subtle);
  mock.method(crypto.subtle, "digest", async (...args) => { await revokeQueue(db); return digest(...args); });
  await assert.rejects(pendingBatch(db, 100, options, epoch, () => 100));
  db.close();
});

test("a row changed after hashing is rejected by the final transaction", async () => {
  const { db, epoch, sent } = await open();
  await claimDelivery(db, sent, 100, options, epoch, () => 100);
  const digest = crypto.subtle.digest.bind(crypto.subtle);
  mock.method(crypto.subtle, "digest", async (...args) => {
    await new Promise((resolve, reject) => {
      const tx = db.transaction("items", "readwrite"), store = tx.objectStore("items");
      const request = store.get("event-a");
      request.onsuccess = () => { const item = request.result; item.payload = "synthetic-changed"; store.put(item); };
      tx.oncomplete = resolve; tx.onabort = reject;
    });
    return digest(...args);
  });
  await assert.rejects(pendingBatch(db, 100, options, epoch, () => 100));
  db.close();
});

test("hashing failures do not expose raw error details", async () => {
  const { db, epoch, sent } = await open();
  mock.method(crypto.subtle, "digest", async () => { throw new Error("synthetic-secret-canary"); });
  await assert.rejects(claimDelivery(db, sent, 100, options, epoch, () => 100), { message: "Queue unavailable" });
  db.close();
});

test("a batch expiring during hashing cannot be claimed or returned", async () => {
  const { db, epoch, sent } = await open();
  let now = 100;
  const digest = crypto.subtle.digest.bind(crypto.subtle);
  mock.method(crypto.subtle, "digest", async (...args) => { now = 1100; return digest(...args); });
  await assert.rejects(claimDelivery(db, sent, 100, options, epoch, () => now));
  mock.restoreAll();
  now = 100;
  await claimDelivery(db, sent, 100, options, epoch, () => now);
  mock.method(crypto.subtle, "digest", async (...args) => { now = 1100; return digest(...args); });
  await assert.rejects(pendingBatch(db, 100, options, epoch, () => now));
  db.close();
});
