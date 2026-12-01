import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { authorizeQueue, revokeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { claimDelivery } from "../../extensions/browser/core/queue/claim.ts";
import { applyOutcome } from "../../extensions/browser/core/queue/ack.ts";
import { pendingBatch } from "../../extensions/browser/core/queue/pending.ts";
import { confirmPending } from "../../extensions/browser/core/queue/confirm.ts";

const device = "22222222-2222-4222-8222-222222222222", token = "s".repeat(43);
const limits = { maxBytes: 4000, maxAgeMs: 1000 };
let counter = 0;
const options = (epoch, allowed = async () => true) => ({ epoch, device, token, allowed,
  signal: new AbortController().signal, limits, clock: () => 100 });
const reply = (confirmed) => new Response(JSON.stringify({ confirmed }),
  { status: 200, headers: { "Content-Type": "application/json" } });
const prepare = async () => {
  const db = await openQueue(indexedDB, `synthetic-confirm-${++counter}`);
  const epoch = await authorizeQueue(db, 100, limits, 0);
  for (const id of ["event-a", "event-b"]) {
    await enqueue(db, { id, payload: JSON.stringify({ event_id: id, device_id: device, payload: {} }) }, 100, limits, epoch);
  }
  const sent = (await snapshot(db, 100, limits, epoch)).items;
  await claimDelivery(db, sent, 100, limits, epoch, () => 100);
  return { db, epoch };
};
afterEach(() => mock.restoreAll());

test("only confirmed events are removed; unknown stays blocked across restart", async () => {
  let { db, epoch } = await prepare();
  const name = db.name;
  const fetch = mock.method(globalThis, "fetch", async (url, request) => {
    assert.equal(url, "http://127.0.0.1:17890/api/v1/ingest/confirm");
    assert.equal(JSON.parse(request.body).length, 2);
    return reply([true, false]);
  });
  assert.deepEqual(await confirmPending(db, options(epoch)), { confirmed: 1, unknown: 1 });
  assert.equal(fetch.mock.callCount(), 1);
  db.close(); db = await openQueue(indexedDB, name);
  assert.deepEqual((await pendingBatch(db, 100, limits, epoch, () => 100)).states, ["unknown"]);
  assert.deepEqual((await snapshot(db, 100, limits, epoch)).items.map((item) => item.id), ["event-b"]);
  db.close();
});

test("a fully confirmed claim is released and denial performs no request", async () => {
  const { db, epoch } = await prepare();
  const fetch = mock.method(globalThis, "fetch", async () => reply([true, true]));
  await assert.rejects(confirmPending(db, options(epoch, async () => false)));
  assert.equal(fetch.mock.callCount(), 0);
  assert.deepEqual(await confirmPending(db, options(epoch)), { confirmed: 2, unknown: 0 });
  assert.equal((await snapshot(db, 100, limits, epoch)).items.length, 0);
  await assert.rejects(pendingBatch(db, 100, limits, epoch, () => 100));
  db.close();
});

test("late confirmation after revocation cannot acknowledge or restore a queue", async () => {
  const { db, epoch } = await prepare();
  let finish, started;
  const entered = new Promise((resolve) => { started = resolve; });
  mock.method(globalThis, "fetch", async () => { started(); return await new Promise((resolve) => { finish = resolve; }); });
  const pending = confirmPending(db, options(epoch));
  await entered;
  await revokeQueue(db);
  finish(reply([true, true]));
  await assert.rejects(pending);
  await assert.rejects(snapshot(db, 100, limits, epoch));
  db.close();
});

test("concurrent requests are excluded and a negative result never triggers a replay", async () => {
  const { db, epoch } = await prepare();
  let finish, started;
  const entered = new Promise((resolve) => { started = resolve; });
  const fetch = mock.method(globalThis, "fetch", async () => { started(); return await new Promise((resolve) => { finish = resolve; }); });
  const first = confirmPending(db, options(epoch));
  await entered;
  await assert.rejects(confirmPending(db, options(epoch)));
  finish(reply([false, false]));
  assert.deepEqual(await first, { confirmed: 0, unknown: 2 });
  assert.equal(fetch.mock.callCount(), 1);
  assert.deepEqual((await pendingBatch(db, 100, limits, epoch, () => 100)).states, ["unknown", "unknown"]);
  db.close();
});

test("expired items and authorization withdrawn during request cannot be acknowledged", async () => {
  for (const expired of [true, false]) {
    const { db, epoch } = await prepare();
    let finish, started, checks = 0;
    const entered = new Promise((resolve) => { started = resolve; });
    mock.method(globalThis, "fetch", async () => { started(); return await new Promise((resolve) => { finish = resolve; }); });
    let now = 100;
    const config = { ...options(epoch, async () => ++checks === 1), clock: () => now };
    if (expired) config.allowed = async () => true;
    const pending = confirmPending(db, config);
    await entered;
    if (expired) now = 1100;
    finish(reply([true, true]));
    await assert.rejects(pending);
    assert.deepEqual((await pendingBatch(db, 100, limits, epoch, () => 100)).states, ["unknown", "unknown"]);
    db.close();
    mock.restoreAll();
  }
});

test("unknown confirmation preserves independently established retryable state", async () => {
  const { db, epoch } = await prepare();
  const pending = await pendingBatch(db, 100, limits, epoch, () => 100);
  await applyOutcome(db, pending.items, { results: ["rejected", "rejected"], codes: ["not_committed", "not_committed"] },
    100, limits, epoch, pending.claim, true);
  mock.method(globalThis, "fetch", async () => reply([false, false]));
  assert.deepEqual(await confirmPending(db, options(epoch)), { confirmed: 0, unknown: 2 });
  assert.deepEqual((await pendingBatch(db, 100, limits, epoch, () => 100)).states, ["retryable", "retryable"]);
  db.close();
});
