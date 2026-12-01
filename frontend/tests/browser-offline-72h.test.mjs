import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { authorizeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { deliverQueue } from "../../extensions/browser/core/queue/delivery.ts";

const device = "22222222-2222-4222-8222-222222222222";
const limits = { maxBytes: 1024 * 1024, maxAgeMs: 7 * 24 * 60 * 60 * 1000 };
const quarterHour = 15 * 60 * 1000, count = 72 * 4;
afterEach(() => mock.restoreAll());

test("simulated 72-hour offline queue reopens and delivers each synthetic row once", async () => {
  const name = `offline-${crypto.randomUUID()}`;
  let db = await openQueue(indexedDB, name);
  const epoch = await authorizeQueue(db, 0, limits, 0);
  for (let index = 0; index < count; index++) {
    const id = `event-${String(index).padStart(3, "0")}`;
    const payload = JSON.stringify({ event_id: id, device_id: device, payload: {} });
    const result = await enqueue(db, { id, payload }, index * quarterHour, limits, epoch);
    assert.equal(result.status, "added");
    assert.equal(result.overflow, 0);
  }
  db.close();
  db = await openQueue(indexedDB, name);
  const received = new Set(), now = 72 * 60 * 60 * 1000;
  const fetch = mock.method(globalThis, "fetch", async (_url, request) => {
    const events = JSON.parse(request.body);
    assert.ok(events.length > 0 && events.length <= 100);
    for (const event of events) {
      assert.equal(received.has(event.event_id), false);
      received.add(event.event_id);
    }
    return new Response(JSON.stringify({ results: events.map(() => "accepted"), codes: events.map(() => null) }),
      { status: 200, headers: { "Content-Type": "application/json" } });
  });
  const options = { epoch, device, token: "s".repeat(43), limits, clock: () => now,
    signal: new AbortController().signal, allowed: async () => true };
  let confirmed = 0;
  for (;;) {
    const result = await deliverQueue(db, options);
    if (result.kind === "empty") break;
    confirmed += result.confirmed;
  }
  assert.equal(confirmed, count);
  assert.equal(received.size, count);
  assert.equal(fetch.mock.callCount(), 3);
  const remaining = await snapshot(db, now, limits, epoch);
  assert.equal(remaining.items.length, 0);
  assert.equal(remaining.expiredTotal, 0);
  assert.equal(remaining.overflowTotal, 0);
  db.close();
});
