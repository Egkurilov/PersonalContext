import assert from "node:assert/strict";
import { test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { authorizeQueue, revokeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { claimDelivery, releaseUnsent } from "../../extensions/browser/core/queue/claim.ts";

const options = { maxBytes: 4000, maxAgeMs: 1000 };
let counter = 0;
const open = async () => {
  const db = await openQueue(indexedDB, `synthetic-claim-${++counter}`);
  const epoch = await authorizeQueue(db, 100, options, 0);
  await enqueue(db, { id: "event-a", payload: "synthetic" }, 100, options, epoch);
  return { db, epoch, sent: (await snapshot(db, 100, options, epoch)).items };
};

test("claim survives reopening and excludes a second connection", async () => {
  let { db, epoch, sent } = await open();
  const name = db.name;
  const claim = await claimDelivery(db, sent, 100, options, epoch, () => 100);
  db.close();
  db = await openQueue(indexedDB, name);
  await assert.rejects(claimDelivery(db, sent, 100, options, epoch, () => 100));
  await releaseUnsent(db, claim, 100, options);
  assert.notEqual(await claimDelivery(db, sent, 100, options, epoch, () => 100), claim);
  db.close();
});

test("simultaneous claims cannot both succeed", async () => {
  const { db, epoch, sent } = await open();
  const other = await openQueue(indexedDB, db.name);
  const results = await Promise.allSettled([
    claimDelivery(db, sent, 100, options, epoch, () => 100), claimDelivery(other, sent, 100, options, epoch, () => 100),
  ]);
  assert.deepEqual(results.map((result) => result.status).sort(), ["fulfilled", "rejected"]);
  db.close(); other.close();
});

test("revocation retains an unresolved claim and prevents a new attempt", async () => {
  const { db, epoch, sent } = await open();
  const claim = await claimDelivery(db, sent, 100, options, epoch, () => 100);
  await revokeQueue(db);
  const fresh = await authorizeQueue(db, 100, options, 1);
  await enqueue(db, { id: "event-b", payload: "synthetic" }, 100, options, fresh);
  const newBatch = (await snapshot(db, 100, options, fresh)).items;
  await assert.rejects(claimDelivery(db, newBatch, 100, options, fresh, () => 100));
  await releaseUnsent(db, claim, 100, options);
  assert.equal(typeof await claimDelivery(db, newBatch, 100, options, fresh, () => 100), "string");
  db.close();
});

test("corrupted claim metadata is blocked after revocation", async () => {
  const { db, epoch, sent } = await open();
  const claim = await claimDelivery(db, sent, 100, options, epoch, () => 100);
  await new Promise((resolve, reject) => {
    const tx = db.transaction("meta", "readwrite");
    const store = tx.objectStore("meta"), request = store.get("state");
    request.onsuccess = () => { const meta = request.result; delete meta.delivery; store.put(meta, "state"); };
    tx.oncomplete = resolve; tx.onabort = reject;
  });
  await revokeQueue(db);
  const fresh = await authorizeQueue(db, 100, options, 1);
  await enqueue(db, { id: "event-b", payload: "synthetic" }, 100, options, fresh);
  const next = (await snapshot(db, 100, options, fresh)).items;
  await assert.rejects(claimDelivery(db, next, 100, options, fresh, () => 100));
  await assert.rejects(releaseUnsent(db, claim, 100, options));
  db.close();
});

test("claim rejects a batch exceeding the request byte limit", async () => {
  const db = await openQueue(indexedDB, `synthetic-claim-${++counter}`);
  const limits = { maxBytes: 3 * 1024 * 1024, maxAgeMs: 1000 };
  const epoch = await authorizeQueue(db, 100, limits, 0);
  for (const id of ["event-a", "event-b"]) {
    await enqueue(db, { id, payload: "x".repeat(600_000) }, 100, limits, epoch);
  }
  const sent = (await snapshot(db, 100, limits, epoch)).items;
  await assert.rejects(claimDelivery(db, sent, 100, limits, epoch, () => 100));
  db.close();
});
