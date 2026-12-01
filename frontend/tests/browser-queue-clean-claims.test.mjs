import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { authorizeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { deliverQueue } from "../../extensions/browser/core/queue/delivery.ts";
import { pendingBatch } from "../../extensions/browser/core/queue/pending.ts";
import { resumeUnconfirmed } from "../../extensions/browser/core/queue/retry.ts";

const device = "22222222-2222-4222-8222-222222222222", token = "s".repeat(43);
const limits = { maxBytes: 4000, maxAgeMs: 100 }, clock = { now: 100 };
let counter = 0;
const add = (db, epoch, id) => enqueue(db,
  { id, payload: JSON.stringify({ event_id: id, device_id: device, payload: {} }) }, clock.now, limits, epoch);
const options = (epoch) => ({ epoch, device, token, limits, clock: () => clock.now,
  signal: new AbortController().signal, allowed: async () => true });
const response = (result, code) => new Response(JSON.stringify({ results: [result], codes: [code] }),
  { status: 200, headers: { "Content-Type": "application/json" } });
async function setup() {
  clock.now = 100;
  const db = await openQueue(indexedDB, `synthetic-clean-claim-${++counter}`);
  const epoch = await authorizeQueue(db, clock.now, limits, 0);
  await add(db, epoch, "old");
  return { db, epoch };
}
afterEach(() => mock.restoreAll());

test("expiry of a completed not_committed record permits later delivery", async () => {
  const { db, epoch } = await setup();
  let calls = 0;
  const fetch = mock.method(globalThis, "fetch", async () => ++calls === 1
    ? response("rejected", "not_committed") : response("accepted", null));
  assert.equal((await deliverQueue(db, options(epoch))).unconfirmed, 1);
  clock.now = 200;
  await add(db, epoch, "new");
  assert.equal((await deliverQueue(db, options(epoch))).confirmed, 1);
  assert.equal(fetch.mock.callCount(), 2);
  assert.equal((await snapshot(db, clock.now, limits, epoch)).expiredTotal, 1);
  db.close();
});

test("expiry never releases an unknown dispatched request", async () => {
  const { db, epoch } = await setup();
  const fetch = mock.method(globalThis, "fetch", async () => { throw new Error("offline"); });
  await assert.rejects(deliverQueue(db, options(epoch)));
  clock.now = 200;
  await snapshot(db, clock.now, limits, epoch);
  await assert.rejects(deliverQueue(db, options(epoch)));
  await add(db, epoch, "new");
  await assert.rejects(deliverQueue(db, options(epoch)));
  assert.equal(fetch.mock.callCount(), 1);
  await assert.rejects(pendingBatch(db, clock.now, limits, epoch, () => clock.now));
  db.close();
});

test("overflow forgets only the completed evicted record", async () => {
  const { db, epoch } = await setup();
  let calls = 0;
  const fetch = mock.method(globalThis, "fetch", async () => ++calls === 1
    ? response("rejected", "not_committed") : response("accepted", null));
  await deliverQueue(db, options(epoch));
  const [old] = (await snapshot(db, clock.now, limits, epoch)).items;
  const cap = new TextEncoder().encode(JSON.stringify(old)).byteLength + 5;
  const small = { ...limits, maxBytes: cap };
  const result = await enqueue(db, { id: "new", payload: old.payload.replace('"old"', '"new"') }, clock.now, small, epoch);
  assert.equal(result.overflow, 1);
  assert.equal((await deliverQueue(db, { ...options(epoch), limits: small })).confirmed, 1);
  assert.equal(fetch.mock.callCount(), 2);
  db.close();
});

test("partial expiry retains and retries the remaining completed item", async () => {
  const { db, epoch } = await setup();
  clock.now = 101;
  await add(db, epoch, "new");
  let calls = 0;
  const fetch = mock.method(globalThis, "fetch", async (_url, request) => {
    calls++;
    if (calls === 1) return new Response(JSON.stringify({ results: ["rejected", "rejected"],
      codes: ["not_committed", "not_committed"] }), { status: 200, headers: { "Content-Type": "application/json" } });
    assert.deepEqual(JSON.parse(request.body).map((item) => item.event_id), ["new"]);
    return response("accepted", null);
  });
  await deliverQueue(db, options(epoch));
  clock.now = 200;
  await snapshot(db, clock.now, limits, epoch);
  assert.deepEqual((await pendingBatch(db, clock.now, limits, epoch, () => clock.now)).states, ["retryable"]);
  assert.equal((await resumeUnconfirmed(db, options(epoch))).confirmed, 1);
  assert.equal(fetch.mock.callCount(), 2);
  db.close();
});

test("failed cleanup rolls back record and retry reference together", async () => {
  const { db, epoch } = await setup();
  mock.method(globalThis, "fetch", async () => response("rejected", "not_committed"));
  await deliverQueue(db, options(epoch));
  await new Promise((resolve, reject) => {
    const tx = db.transaction("items", "readwrite");
    tx.objectStore("items").add({ id: "bad", created: 101, payload: 7 });
    tx.oncomplete = resolve; tx.onabort = reject;
  });
  await assert.rejects(snapshot(db, 200, limits, epoch));
  await new Promise((resolve, reject) => {
    const tx = db.transaction("items", "readwrite"); tx.objectStore("items").delete("bad");
    tx.oncomplete = resolve; tx.onabort = reject;
  });
  assert.deepEqual((await pendingBatch(db, 100, limits, epoch, () => 100)).states, ["retryable"]);
  db.close();
});
