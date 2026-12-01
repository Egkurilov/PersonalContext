import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { authorizeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { claimDelivery } from "../../extensions/browser/core/queue/claim.ts";
import { confirmPending } from "../../extensions/browser/core/queue/confirm.ts";

const device = "22222222-2222-4222-8222-222222222222", token = "s".repeat(43);
const limits = { maxBytes: 4000, maxAgeMs: 1000 };
afterEach(() => mock.restoreAll());

test("another connection cannot confirm a changed item using an old response", async () => {
  const db = await openQueue(indexedDB, "synthetic-confirm-race"), other = await openQueue(indexedDB, db.name);
  const epoch = await authorizeQueue(db, 100, limits, 0);
  await enqueue(db, { id: "event-a", payload: JSON.stringify({ event_id: "event-a", device_id: device }) }, 100, limits, epoch);
  const sent = (await snapshot(db, 100, limits, epoch)).items;
  await claimDelivery(db, sent, 100, limits, epoch, () => 100);
  const options = { epoch, device, token, allowed: async () => true,
    signal: new AbortController().signal, limits, clock: () => 100 };
  let finish, started;
  const entered = new Promise((resolve) => { started = resolve; });
  mock.method(globalThis, "fetch", async () => { started(); return await new Promise((resolve) => { finish = resolve; }); });
  const pending = confirmPending(db, options);
  await entered;
  await assert.rejects(confirmPending(other, options));
  await new Promise((resolve, reject) => {
    const tx = other.transaction("items", "readwrite"), store = tx.objectStore("items"), req = store.get("event-a");
    req.onsuccess = () => { const item = req.result; item.payload += " "; store.put(item); };
    tx.oncomplete = resolve; tx.onabort = reject;
  });
  finish(new Response(JSON.stringify({ confirmed: [true] }), { headers: { "Content-Type": "application/json" } }));
  await assert.rejects(pending);
  assert.equal((await snapshot(other, 100, limits, epoch)).items.length, 1);
  db.close(); other.close();
});
