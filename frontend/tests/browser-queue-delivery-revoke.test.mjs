import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { authorizeQueue, revokeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { deliverQueue } from "../../extensions/browser/core/queue/delivery.ts";
import { claimDelivery, releaseUnsent } from "../../extensions/browser/core/queue/claim.ts";

const device = "22222222-2222-4222-8222-222222222222";
const token = "s".repeat(43), limits = { maxBytes: 4000, maxAgeMs: 1000 };
let counter = 0;
const reply = () => new Response('{"results":["accepted"],"codes":[null]}',
  { status: 200, headers: { "Content-Type": "application/json" } });
const open = async () => {
  const db = await openQueue(indexedDB, `synthetic-delivery-revoke-${++counter}`);
  const epoch = await authorizeQueue(db, 100, limits, 0);
  await enqueue(db, { id: "event-a", payload: JSON.stringify({ event_id: "event-a", device_id: device }) }, 100, limits, epoch);
  return { db, epoch };
};
const options = (epoch, allowed = async () => true) =>
  ({ epoch, device, token, allowed, signal: new AbortController().signal, limits, clock: () => 100, maxAttempts: 1 });
afterEach(() => mock.restoreAll());

test("withdrawn permission after sending never applies an acknowledgement", async () => {
  const { db, epoch } = await open();
  let allowed = true;
  const fetch = mock.method(globalThis, "fetch", async () => { allowed = false; return reply(); });
  await assert.rejects(deliverQueue(db, options(epoch, async () => allowed)));
  assert.equal(fetch.mock.callCount(), 1);
  assert.equal((await snapshot(db, 100, limits, epoch)).items.length, 1);
  db.close();
});

test("queue revocation during dispatch prevents a late acknowledgement from restoring data", async () => {
  const { db, epoch } = await open();
  const fetch = mock.method(globalThis, "fetch", async () => { await revokeQueue(db); return reply(); });
  await assert.rejects(deliverQueue(db, options(epoch)));
  assert.equal(fetch.mock.callCount(), 1);
  const fresh = await authorizeQueue(db, 100, limits, 1);
  assert.equal((await snapshot(db, 100, limits, fresh)).items.length, 0);
  db.close();
});

test("cancellation after claim but before dispatch releases the known-unsent claim", async () => {
  const { db, epoch } = await open();
  const controller = new AbortController();
  const fetch = mock.method(globalThis, "fetch", async () => reply());
  let clocks = 0;
  const clock = () => { if (++clocks === 2) controller.abort(); return 100; };
  await assert.rejects(deliverQueue(db, { ...options(epoch), signal: controller.signal, clock }));
  assert.equal(fetch.mock.callCount(), 0);
  const sent = (await snapshot(db, 100, limits, epoch)).items;
  const claim = await claimDelivery(db, sent, 100, limits, epoch, () => 100);
  await releaseUnsent(db, claim, 100, limits);
  db.close();
});
