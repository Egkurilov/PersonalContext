import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { authorizeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { claimDelivery } from "../../extensions/browser/core/queue/claim.ts";
import { applyOutcome } from "../../extensions/browser/core/queue/ack.ts";
import { pendingBatch } from "../../extensions/browser/core/queue/pending.ts";
import { resumeUnconfirmed } from "../../extensions/browser/core/queue/retry.ts";

const device = "22222222-2222-4222-8222-222222222222", token = "s".repeat(43);
const limits = { maxBytes: 4000, maxAgeMs: 1000 };
let counter = 0;
const options = (epoch, allowed = async () => true) => ({ epoch, device, token, allowed,
  signal: new AbortController().signal, limits, clock: () => 100, maxAttempts: 1 });
const reply = (result, code) => new Response(JSON.stringify({ results: [result], codes: [code] }),
  { status: 200, headers: { "Content-Type": "application/json" } });
const prepare = async (result = "rejected", code = "not_committed") => {
  const db = await openQueue(indexedDB, `synthetic-retry-${++counter}`);
  const epoch = await authorizeQueue(db, 100, limits, 0);
  const payload = JSON.stringify({ event_id: "event-a", device_id: device, payload: {} });
  await enqueue(db, { id: "event-a", payload }, 100, limits, epoch);
  const sent = (await snapshot(db, 100, limits, epoch)).items;
  const claim = await claimDelivery(db, sent, 100, limits, epoch, () => 100);
  if (result !== null) await applyOutcome(db, sent, { results: [result], codes: [code] }, 100, limits, epoch, claim, true);
  return { db, epoch, payload };
};
afterEach(() => mock.restoreAll());

test("retries the exact unconfirmed item after fresh policy and clears on duplicate", async () => {
  const { db, epoch, payload } = await prepare();
  let checks = 0;
  const fetch = mock.method(globalThis, "fetch", async (_url, request) => {
    assert.deepEqual(JSON.parse(request.body), [JSON.parse(payload)]);
    return reply("duplicate", null);
  });
  const result = await resumeUnconfirmed(db, options(epoch, async () => { checks++; return true; }));
  assert.equal(result.confirmed, 1);
  assert.ok(checks >= 3);
  assert.equal(fetch.mock.callCount(), 1);
  assert.equal((await snapshot(db, 100, limits, epoch)).items.length, 0);
  db.close();
});

test("denial, unknown outcome and conflict never invoke transport", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => reply("accepted", null));
  for (const [result, code, allowed] of [["rejected", "not_committed", false], [null, null, true],
    ["conflict", "identity_conflict", true]]) {
    const { db, epoch } = await prepare(result, code);
    await assert.rejects(resumeUnconfirmed(db, options(epoch, async () => allowed)));
    assert.equal((await snapshot(db, 100, limits, epoch)).items.length, 1);
    db.close();
  }
  assert.equal(fetch.mock.callCount(), 0);
});

test("failed retry stays blocked after reopening", async () => {
  let { db, epoch } = await prepare();
  const name = db.name;
  const fetch = mock.method(globalThis, "fetch", async () => { throw new Error("synthetic"); });
  await assert.rejects(resumeUnconfirmed(db, options(epoch)));
  db.close(); db = await openQueue(indexedDB, name);
  assert.deepEqual((await pendingBatch(db, 100, limits, epoch, () => 100)).states, ["retrying"]);
  await assert.rejects(resumeUnconfirmed(db, options(epoch)));
  assert.equal(fetch.mock.callCount(), 1);
  db.close();
});

test("legacy unconfirmed state is not evidence of a single attempt", async () => {
  const { db, epoch } = await prepare();
  const pending = await pendingBatch(db, 100, limits, epoch, () => 100);
  await new Promise((resolve, reject) => {
    const tx = db.transaction("meta", "readwrite"), store = tx.objectStore("meta"), req = store.get("state");
    req.onsuccess = () => { const meta = req.result; meta.deliveryRefs[0].state = "unconfirmed"; store.put(meta, "state"); };
    tx.oncomplete = resolve; tx.onabort = reject;
  });
  assert.equal(pending.states[0], "retryable");
  const fetch = mock.method(globalThis, "fetch", async () => reply("accepted", null));
  await assert.rejects(resumeUnconfirmed(db, options(epoch)));
  assert.equal(fetch.mock.callCount(), 0);
  db.close();
});
