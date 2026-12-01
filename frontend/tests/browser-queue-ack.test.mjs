import assert from "node:assert/strict";
import { test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { applyOutcome } from "../../extensions/browser/core/queue/ack.ts";

const options = { maxBytes: 4000, maxAgeMs: 1000 };
let counter = 0;
const open = () => openQueue(indexedDB, `synthetic-ack-${++counter}`);
const response = { results: ["accepted", "duplicate", "rejected", "rejected", "conflict"],
  codes: [null, null, "invalid_event", "not_committed", "identity_conflict"] };

test("mixed response removes confirmed and permanent entries atomically", async () => {
  const db = await open();
  for (let i = 0; i < 5; i++) await enqueue(db, { id: `event-${i}`, payload: `synthetic-${i}` }, 10 + i, options);
  const sent = (await snapshot(db, 20, options)).items;
  const result = await applyOutcome(db, sent, response, 21, options);
  assert.deepEqual(result, { confirmed: 2, permanent: 1, unconfirmed: 1, conflicts: 1, rejectedTotal: 1 });
  const remaining = await snapshot(db, 22, options);
  assert.deepEqual(remaining.items.map((item) => item.id), ["event-3", "event-4"]);
  assert.equal(remaining.rejectedTotal, 1);
  db.close();
});

test("invalid and stale responses cannot remove any other row", async () => {
  const db = await open();
  await enqueue(db, { id: "event-a", payload: "one" }, 10, options);
  await enqueue(db, { id: "event-b", payload: "two" }, 10, options);
  const sent = (await snapshot(db, 10, options)).items;
  await assert.rejects(applyOutcome(db, sent, { results: ["accepted"], codes: [null] }, 10, options));
  await assert.rejects(applyOutcome(db, [sent[0], sent[0]], { results: ["accepted", "duplicate"], codes: [null, null] }, 10, options));
  const changed = [{ ...sent[0], payload: "altered" }, sent[1]];
  await assert.rejects(applyOutcome(db, changed, { results: ["accepted", "duplicate"], codes: [null, null] }, 10, options));
  assert.deepEqual((await snapshot(db, 10, options)).items.map((item) => item.id), ["event-a", "event-b"]);
  db.close();
});

test("old acknowledgement cannot delete a same-id replacement", async () => {
  const db = await open();
  await enqueue(db, { id: "event-a", payload: "same" }, 10, options);
  const sent = (await snapshot(db, 10, options)).items;
  await new Promise((resolve, reject) => {
    const tx = db.transaction("items", "readwrite");
    tx.objectStore("items").delete("event-a");
    tx.oncomplete = resolve;
    tx.onabort = reject;
  });
  await enqueue(db, { id: "event-a", payload: "same" }, 10, options);
  await assert.rejects(applyOutcome(db, sent, { results: ["accepted"], codes: [null] }, 10, options));
  assert.equal((await snapshot(db, 10, options)).items.length, 1);
  db.close();
});
