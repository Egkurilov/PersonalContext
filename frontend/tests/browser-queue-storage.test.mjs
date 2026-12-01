import assert from "node:assert/strict";
import { test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { enqueue as rawEnqueue, snapshot as rawSnapshot } from "../../extensions/browser/core/queue/storage.ts";
import { authorizeQueue } from "../../extensions/browser/core/queue/gate.ts";

const options = { maxBytes: 204, maxAgeMs: 100 };
let counter = 0;
const epochs = new WeakMap();
const bind = async (db, now = 0) => { epochs.set(db, await authorizeQueue(db, now, options, 0)); return db; };
const open = async () => bind(await openQueue(indexedDB, `synthetic-queue-${++counter}`));
const enqueue = (db, value, now, opts) => rawEnqueue(db, value, now, opts, epochs.get(db));
const snapshot = (db, now, opts) => rawSnapshot(db, now, opts, epochs.get(db));
const item = (id, payload) => ({ id, payload });

test("queue survives reopening and duplicate retry is idempotent", async () => {
  const db = await open();
  const name = db.name;
  assert.equal((await enqueue(db, item("event-a", "hello"), 10, options)).status, "added");
  assert.equal((await enqueue(db, item("event-a", "hello"), 11, options)).status, "duplicate");
  assert.equal((await enqueue(db, item("event-a", "other"), 12, options)).status, "conflict");
  db.close();
  const reopened = await bind(await openQueue(indexedDB, name), 13);
  assert.deepEqual((await snapshot(reopened, 13, options)).items.map((x) => [x.id, x.payload]), [["event-a", "hello"]]);
  reopened.close();
});

test("overflow evicts oldest entries and expiration drops entries at the boundary", async () => {
  const db = await open();
  await enqueue(db, item("event-a", "12345678"), 10, options);
  await enqueue(db, item("event-b", "abcdefgh"), 11, options);
  const result = await enqueue(db, item("event-c", "xyz"), 12, options);
  assert.equal(result.overflow, 1);
  assert.deepEqual((await snapshot(db, 12, options)).items.map((x) => x.id), ["event-b", "event-c"]);
  const after = await snapshot(db, 111, options);
  assert.deepEqual(after.items.map((x) => x.id), ["event-c"]);
  assert.equal(after.expired, 1);
  assert.equal(after.overflowTotal, 1);
  assert.equal(after.expiredTotal, 1);
  db.close();
});

test("concurrent duplicate attempts serialize without creating extra entries", async () => {
  const db = await open();
  const second = await bind(await openQueue(indexedDB, db.name));
  const result = await Promise.all([
    enqueue(db, item("event-a", "hello"), 10, options),
    enqueue(second, item("event-a", "hello"), 10, options),
  ]);
  assert.deepEqual(result.map((x) => x.status).sort(), ["added", "duplicate"]);
  assert.deepEqual((await snapshot(db, 10, options)).items.map((x) => x.id), ["event-a"]);
  second.close();
  db.close();
});

test("failed cleanup rolls back earlier deletions and metadata changes", async () => {
  const db = await open();
  await enqueue(db, item("event-a", "hello"), 10, options);
  await new Promise((resolve, reject) => {
    const tx = db.transaction("items", "readwrite");
    tx.objectStore("items").add({ id: "event-b", payload: 7, created: 11 });
    tx.oncomplete = resolve;
    tx.onabort = reject;
  });
  await assert.rejects(snapshot(db, 110, options));
  const state = await new Promise((resolve, reject) => {
    const tx = db.transaction(["items", "meta"], "readonly");
    const request = tx.objectStore("items").get("event-a");
    const meta = tx.objectStore("meta").get("state");
    tx.oncomplete = () => resolve([request.result, meta.result]);
    tx.onabort = reject;
  });
  assert.equal(state[0].payload, "hello");
  assert.equal(state[1].last, 10);
  assert.equal(state[1].expired, 0);
  db.close();
});

test("capacity counts UTF-8 bytes and counters survive reopen", async () => {
  let db = await open();
  const name = db.name;
  await enqueue(db, item("event-a", "яяяя"), 10, options);
  await enqueue(db, item("event-b", "123456789"), 11, options);
  db.close();
  db = await bind(await openQueue(indexedDB, name), 11);
  const result = await snapshot(db, 11, options);
  assert.deepEqual(result.items.map((x) => x.id), ["event-b"]);
  assert.equal(result.overflowTotal, 1);
  db.close();
});

test("invalid inputs and backward clocks do not mutate the queue", async () => {
  const db = await open();
  await enqueue(db, item("event-a", "synthetic"), 10, options);
  await assert.rejects(enqueue(db, item("event-b", "bad"), 9, options));
  await assert.rejects(enqueue(db, item("event-b", "x".repeat(205)), 11, options));
  await assert.rejects(enqueue(db, item("event/b", "x"), 11, options));
  assert.deepEqual((await snapshot(db, 11, options)).items.map((x) => x.id), ["event-a"]);
  db.close();
});
