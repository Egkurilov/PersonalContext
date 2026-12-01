import assert from "node:assert/strict";
import { test } from "node:test";
import { indexedDB } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { authorizeQueue, revokeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { claimDelivery } from "../../extensions/browser/core/queue/claim.ts";
import { applyOutcome } from "../../extensions/browser/core/queue/ack.ts";
import { pendingBatch } from "../../extensions/browser/core/queue/pending.ts";
import { beginRetry } from "../../extensions/browser/core/queue/retryClaim.ts";

const limits = { maxBytes: 4000, maxAgeMs: 1000 };
let counter = 0;
async function prepare() {
  const db = await openQueue(indexedDB, `synthetic-race-${++counter}`);
  const epoch = await authorizeQueue(db, 100, limits, 0);
  await enqueue(db, { id: "event-a", payload: "synthetic" }, 100, limits, epoch);
  const items = (await snapshot(db, 100, limits, epoch)).items;
  const claim = await claimDelivery(db, items, 100, limits, epoch, () => 100);
  await applyOutcome(db, items, { results: ["rejected"], codes: ["not_committed"] }, 100, limits, epoch, claim, true);
  return { db, epoch, items, claim };
}

test("two connections cannot claim one retry", async () => {
  const { db, epoch, items, claim } = await prepare();
  const other = await openQueue(indexedDB, db.name);
  const outcomes = await Promise.allSettled([db, other].map((connection) =>
    beginRetry(connection, items, claim, 100, limits, epoch, () => 100)));
  assert.equal(outcomes.filter((result) => result.status === "fulfilled").length, 1);
  assert.deepEqual((await pendingBatch(db, 100, limits, epoch, () => 100)).states, ["retrying"]);
  other.close(); db.close();
});

test("revocation while hashing prevents a retry claim", async () => {
  const { db, epoch, items, claim } = await prepare();
  const original = crypto.subtle.digest.bind(crypto.subtle);
  const digest = crypto.subtle.digest;
  crypto.subtle.digest = async (...args) => { await revokeQueue(db); return original(...args); };
  try { await assert.rejects(beginRetry(db, items, claim, 100, limits, epoch, () => 100)); }
  finally { crypto.subtle.digest = digest; }
  const fresh = await authorizeQueue(db, 100, limits, 1);
  assert.equal((await snapshot(db, 100, limits, fresh)).items.length, 0);
  db.close();
});
