import assert from "node:assert/strict";
import { test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { authorizeQueue, revokeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { claimDelivery } from "../../extensions/browser/core/queue/claim.ts";
import { applyOutcome } from "../../extensions/browser/core/queue/ack.ts";
import { pendingBatch } from "../../extensions/browser/core/queue/pending.ts";

const options = { maxBytes: 4000, maxAgeMs: 1000 };
let counter = 0;
const open = async () => {
  const db = await openQueue(indexedDB, `synthetic-pending-${++counter}`);
  const epoch = await authorizeQueue(db, 100, options, 0);
  for (const id of ["event-a", "event-b", "event-c"]) await enqueue(db, { id, payload: `synthetic-${id}` }, 100, options, epoch);
  const sent = (await snapshot(db, 100, options, epoch)).items;
  const claim = await claimDelivery(db, sent, 100, options, epoch, () => 100);
  return { db, epoch, sent, claim };
};

test("reopened database resolves only the originally claimed records", async () => {
  let { db, epoch, sent, claim } = await open();
  const name = db.name;
  await enqueue(db, { id: "event-d", payload: "synthetic-new" }, 100, options, epoch);
  db.close(); db = await openQueue(indexedDB, name);
  const pending = await pendingBatch(db, 100, options, epoch, () => 100);
  assert.equal(pending.claim, claim);
  assert.deepEqual(pending.items, sent);
  assert.deepEqual(pending.states, ["unknown", "unknown", "unknown"]);
  db.close();
});

test("partial results keep only unconfirmed and conflict references", async () => {
  const { db, epoch, sent, claim } = await open();
  await applyOutcome(db, sent, { results: ["accepted", "rejected", "conflict"],
    codes: [null, "not_committed", "identity_conflict"] }, 100, options, epoch, claim);
  const pending = await pendingBatch(db, 100, options, epoch, () => 100);
  assert.deepEqual(pending.items.map((item) => item.id), ["event-b", "event-c"]);
  assert.deepEqual(pending.states, ["unconfirmed", "conflict"]);
  db.close();
});

test("replaced and revoked records cannot be reconstructed", async () => {
  const { db, epoch } = await open();
  await new Promise((resolve, reject) => {
    const tx = db.transaction("items", "readwrite");
    tx.objectStore("items").delete("event-a");
    tx.oncomplete = resolve; tx.onabort = reject;
  });
  await enqueue(db, { id: "event-a", payload: "synthetic-event-a" }, 100, options, epoch);
  await assert.rejects(pendingBatch(db, 100, options, epoch, () => 100));
  await revokeQueue(db);
  const fresh = await authorizeQueue(db, 100, options, 1);
  await assert.rejects(pendingBatch(db, 100, options, fresh, () => 100));
  const meta = await new Promise((resolve, reject) => {
    const tx = db.transaction("meta", "readonly"), request = tx.objectStore("meta").get("state");
    tx.oncomplete = () => resolve(request.result); tx.onabort = reject;
  });
  assert.equal(meta.deliveryRefs, null);
  db.close();
});

test("payload tampering without generation change cannot be recovered or acknowledged", async () => {
  const { db, epoch, claim } = await open();
  await new Promise((resolve, reject) => {
    const tx = db.transaction("items", "readwrite"), store = tx.objectStore("items");
    const request = store.get("event-a");
    request.onsuccess = () => { const item = request.result; item.payload = "synthetic-tampered"; store.put(item); };
    tx.oncomplete = resolve; tx.onabort = reject;
  });
  const tampered = (await snapshot(db, 100, options, epoch)).items;
  await assert.rejects(pendingBatch(db, 100, options, epoch, () => 100));
  await assert.rejects(applyOutcome(db, tampered, { results: ["accepted", "accepted", "accepted"],
    codes: [null, null, null] }, 100, options, epoch, claim));
  assert.equal((await snapshot(db, 100, options, epoch)).items.length, 3);
  db.close();
});

test("expired pending data is not returned for reconstruction", async () => {
  const { db, epoch } = await open();
  await assert.rejects(pendingBatch(db, 1100, options, epoch, () => 1100));
  db.close();
});
