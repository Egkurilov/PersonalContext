import assert from "node:assert/strict";
import { test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { applyOutcome } from "../../extensions/browser/core/queue/ack.ts";
import { authorizeQueue, queueRevision, revokeQueue } from "../../extensions/browser/core/queue/gate.ts";

const options = { maxBytes: 4000, maxAgeMs: 1000 };
let counter = 0;
const open = () => openQueue(indexedDB, `synthetic-revoke-${++counter}`);

test("queue begins closed; revocation clears and invalidates the previous epoch across reopen", async () => {
  let db = await open();
  const name = db.name;
  await assert.rejects(enqueue(db, { id: "event-a", payload: "synthetic" }, 10, options, "invalid"));
  const epoch = await authorizeQueue(db, 10, options, 0);
  await enqueue(db, { id: "event-a", payload: "synthetic" }, 10, options, epoch);
  const sent = (await snapshot(db, 10, options, epoch)).items;
  await revokeQueue(db);
  let read = false;
  const input = { get id() { read = true; return "event-b"; }, payload: "synthetic" };
  await assert.rejects(enqueue(db, input, 11, options, epoch));
  assert.equal(read, false);
  let responseRead = false;
  const response = { get results() { responseRead = true; return ["accepted"]; }, codes: [null] };
  await assert.rejects(applyOutcome(db, sent, response, 11, options, epoch));
  assert.equal(responseRead, false);
  db.close();
  db = await openQueue(indexedDB, name);
  assert.equal(await queueRevision(db), 1);
  await assert.rejects(snapshot(db, 11, options, epoch));
  await assert.rejects(authorizeQueue(db, 11, options, 0));
  const next = await authorizeQueue(db, 11, options, 1);
  assert.notEqual(next, epoch);
  assert.equal((await snapshot(db, 11, options, next)).items.length, 0);
  db.close();
});

test("an authorization started against an old revision cannot follow revocation", async () => {
  const db = await open();
  const other = await openQueue(indexedDB, db.name);
  await authorizeQueue(db, 10, options, 0);
  const [revoked, stale] = await Promise.allSettled([
    revokeQueue(other), authorizeQueue(db, 10, options, 0),
  ]);
  assert.equal(revoked.status, "fulfilled");
  assert.equal(stale.status, "rejected");
  assert.equal(await queueRevision(db), 1);
  other.close();
  db.close();
});

test("revocation clears a queue with corrupt metadata while preventing reactivation", async () => {
  const db = await open();
  const epoch = await authorizeQueue(db, 10, options, 0);
  await enqueue(db, { id: "event-a", payload: "synthetic" }, 10, options, epoch);
  await new Promise((resolve, reject) => {
    const tx = db.transaction("meta", "readwrite");
    tx.objectStore("meta").put("corrupt", "state");
    tx.oncomplete = resolve;
    tx.onabort = reject;
  });
  await revokeQueue(db);
  await assert.rejects(queueRevision(db));
  const count = await new Promise((resolve, reject) => {
    const tx = db.transaction("items", "readonly");
    const request = tx.objectStore("items").count();
    tx.oncomplete = () => resolve(request.result);
    tx.onabort = reject;
  });
  assert.equal(count, 0);
  db.close();
});

test("a missing revision beside an existing epoch fails closed", async () => {
  const db = await open();
  const epoch = await authorizeQueue(db, 10, options, 0);
  await enqueue(db, { id: "event-a", payload: "synthetic" }, 10, options, epoch);
  await new Promise((resolve, reject) => {
    const tx = db.transaction("meta", "readwrite");
    const store = tx.objectStore("meta");
    const request = store.get("state");
    request.onsuccess = () => { const meta = request.result; delete meta.revocations; store.put(meta, "state"); };
    tx.oncomplete = resolve;
    tx.onabort = reject;
  });
  await assert.rejects(queueRevision(db));
  await revokeQueue(db);
  await assert.rejects(queueRevision(db));
  db.close();
});

test("revocation is effective even when the clock moves backwards", async () => {
  const db = await open();
  const epoch = await authorizeQueue(db, 100, options, 0);
  await enqueue(db, { id: "event-a", payload: "synthetic" }, 100, options, epoch);
  await revokeQueue(db);
  await assert.rejects(authorizeQueue(db, 99, options, 1));
  const next = await authorizeQueue(db, 100, options, 1);
  assert.equal((await snapshot(db, 100, options, next)).items.length, 0);
  db.close();
});

test("concurrent enqueue cannot survive a completed revocation", async () => {
  const db = await open();
  const other = await openQueue(indexedDB, db.name);
  const epoch = await authorizeQueue(db, 10, options, 0);
  await Promise.allSettled([enqueue(db, { id: "event-a", payload: "synthetic" }, 10, options, epoch), revokeQueue(other)]);
  await assert.rejects(enqueue(db, { id: "event-b", payload: "synthetic" }, 10, options, epoch));
  const next = await authorizeQueue(db, 10, options, 1);
  assert.equal((await snapshot(db, 10, options, next)).items.length, 0);
  other.close();
  db.close();
});
