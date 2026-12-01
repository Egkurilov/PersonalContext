import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { authorizeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { claimDelivery } from "../../extensions/browser/core/queue/claim.ts";
import { deliverQueue } from "../../extensions/browser/core/queue/delivery.ts";

const device = "22222222-2222-4222-8222-222222222222";
const token = "s".repeat(43);
const limits = { maxBytes: 4000, maxAgeMs: 1000 };
let counter = 0;
const reply = (results, codes) => new Response(JSON.stringify({ results, codes }),
  { status: 200, headers: { "Content-Type": "application/json" } });
const open = async () => {
  const db = await openQueue(indexedDB, `synthetic-delivery-${++counter}`);
  const epoch = await authorizeQueue(db, 100, limits, 0);
  return { db, epoch };
};
const add = (db, epoch, id, d = device) => enqueue(db,
  { id, payload: JSON.stringify({ event_id: id, device_id: d, payload: {} }) }, 100, limits, epoch);
const options = (epoch, allowed = async () => true, signal = new AbortController().signal) =>
  ({ epoch, device, token, allowed, signal, limits, clock: () => 100, maxAttempts: 1 });
afterEach(() => mock.restoreAll());

test("delivers an immutable batch and retains unconfirmed records", async () => {
  const { db, epoch } = await open();
  await add(db, epoch, "event-a");
  await add(db, epoch, "event-b");
  const fetch = mock.method(globalThis, "fetch", async () => reply(["accepted", "rejected"], [null, "not_committed"]));
  const result = await deliverQueue(db, options(epoch));
  assert.equal(fetch.mock.calls[0].arguments[0], "http://127.0.0.1:17890/api/v1/ingest/batch");
  assert.equal(result.confirmed, 1);
  assert.equal(result.unconfirmed, 1);
  assert.deepEqual((await snapshot(db, 100, limits, epoch)).items.map((item) => item.id), ["event-b"]);
  await assert.rejects(deliverQueue(db, options(epoch)));
  assert.equal(fetch.mock.callCount(), 1);
  const second = await openQueue(indexedDB, db.name);
  const pending = (await snapshot(second, 100, limits, epoch)).items;
  await assert.rejects(claimDelivery(second, pending, 100, limits, epoch, () => 100));
  second.close();
  db.close();
});

test("denied consent and malformed metadata never invoke transport", async () => {
  const { db, epoch } = await open();
  await add(db, epoch, "event-a", "wrong-device");
  const fetch = mock.method(globalThis, "fetch", async () => reply(["accepted"], [null]));
  await assert.rejects(deliverQueue(db, options(epoch, async () => false)));
  await assert.rejects(deliverQueue(db, options(epoch)));
  assert.equal(fetch.mock.callCount(), 0);
  assert.equal((await snapshot(db, 100, limits, epoch)).items.length, 1);
  db.close();
});

test("an aborted unknown send retains the row and blocks overlapping attempts", async () => {
  const { db, epoch } = await open();
  await add(db, epoch, "event-a");
  const controller = new AbortController();
  const fetch = mock.method(globalThis, "fetch", async () => {
    controller.abort();
    return new Promise(() => {});
  });
  await assert.rejects(deliverQueue(db, options(epoch, async () => true, controller.signal)),
    { message: "Queue delivery unavailable" });
  await assert.rejects(deliverQueue(db, options(epoch)));
  assert.equal(fetch.mock.callCount(), 1);
  assert.equal((await snapshot(db, 100, limits, epoch)).items.length, 1);
  db.close();
});

test("another attempt cannot release the first attempt's lock", async () => {
  const { db, epoch } = await open();
  await add(db, epoch, "event-a");
  let release, started;
  const arrived = new Promise((resolve) => { started = resolve; });
  const response = new Promise((resolve) => { release = resolve; });
  const fetch = mock.method(globalThis, "fetch", async () => { started(); return response; });
  const first = deliverQueue(db, options(epoch));
  await arrived;
  await assert.rejects(deliverQueue(db, options(epoch)));
  await assert.rejects(deliverQueue(db, options(epoch)));
  assert.equal(fetch.mock.callCount(), 1);
  release(reply(["accepted"], [null]));
  assert.equal((await first).confirmed, 1);
  db.close();
});

test("a batch exceeding the request limit leaves later records queued", async () => {
  const { db, epoch } = await open();
  const largeLimits = { maxBytes: 3 * 1024 * 1024, maxAgeMs: 1000 };
  for (const id of ["event-a", "event-b"]) {
    await enqueue(db, { id, payload: JSON.stringify({ event_id: id, device_id: device, text: "x".repeat(600_000) }) },
      100, largeLimits, epoch);
  }
  const fetch = mock.method(globalThis, "fetch", async (_url, request) => {
    assert.ok(new TextEncoder().encode(request.body).length <= 1024 * 1024);
    assert.equal(JSON.parse(request.body).length, 1);
    return reply(["accepted"], [null]);
  });
  assert.equal((await deliverQueue(db, { ...options(epoch), limits: largeLimits })).confirmed, 1);
  assert.deepEqual((await snapshot(db, 100, largeLimits, epoch)).items.map((item) => item.id), ["event-b"]);
  assert.equal((await deliverQueue(db, { ...options(epoch), limits: largeLimits })).confirmed, 1);
  assert.equal((await snapshot(db, 100, largeLimits, epoch)).items.length, 0);
  assert.equal(fetch.mock.callCount(), 2);
  db.close();
});
