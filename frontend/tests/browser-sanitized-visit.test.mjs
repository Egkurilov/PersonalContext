import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { indexedDB, IDBObjectStore } from "fake-indexeddb";
import { openQueue } from "../../extensions/browser/core/queue/storageDb.ts";
import { authorizeQueue } from "../../extensions/browser/core/queue/gate.ts";
import { snapshot } from "../../extensions/browser/core/queue/storage.ts";
import { startLifecycleFence } from "../../extensions/browser/core/activity/lifecycle.ts";
import { createEligibilityReader } from "../../extensions/browser/core/activity/eligibility.ts";
import { enqueueSanitizedVisit } from "../../extensions/browser/core/activity/enqueueVisit.ts";

const event = () => {
  const listeners = new Set();
  return { addListener: (fn) => listeners.add(fn), removeListener: (fn) => listeners.delete(fn),
    fire: () => { for (const fn of listeners) fn(); } };
};
const limits = { maxBytes: 16_000, maxAgeMs: 1000 }, stamp = 1_767_225_600_000;
let counter = 0;
async function setup() {
  const changed = event(), controller = new AbortController();
  const browser = { tabs: { onActivated: event(), onUpdated: changed, onRemoved: event(), onReplaced: event(),
    query: async () => [{ id: 4, windowId: 8, active: true, incognito: false }] },
    windows: { onFocusChanged: event(), getLastFocused: async () => ({ id: 8, focused: true, state: "normal", type: "normal" }) },
    idle: { onStateChanged: event(), queryState: async () => "active" },
    permissions: { onRemoved: event(), contains: async () => true }, runtime: { onSuspend: event() } };
  const allowed = async () => true, fence = await startLifecycleFence(browser, controller.signal, allowed);
  const observation = await createEligibilityReader(browser, fence)(controller.signal, allowed);
  const db = await openQueue(indexedDB, `synthetic-visit-${++counter}`), epoch = await authorizeQueue(db, stamp, limits, 0);
  const options = { signal: controller.signal, allowed, fence, revision: fence.snapshot(), limits, epoch,
    clock: () => stamp, issuedAtMs: stamp - 1000, expiresAtMs: stamp + 600_000, policyVersion: 3,
    deviceId: "22222222-2222-4222-8222-222222222222", sourceId: "33333333-3333-4333-8333-333333333333",
    eventId: "11111111-1111-4111-8111-111111111111", timezone: "UTC", collectorVersion: "0.1.0",
    allowedDomains: ["example.org"], deniedDomains: [], privateState: false, sensitivity: "ordinary", observation };
  return { db, changed, controller, fence, options, epoch };
}
afterEach(() => mock.restoreAll());

test("stores only sanitized metadata in a stable schema-shaped visit", async () => {
  const f = await setup(), raw = { url: "https://example.org/article?synthetic=discard#fragment", title: "Synthetic &amp; article" };
  assert.equal((await enqueueSanitizedVisit(f.db, () => raw, f.options)).status, "added");
  const rows = (await snapshot(f.db, stamp, limits, f.epoch)).items;
  assert.equal(rows.length, 1);
  const visit = JSON.parse(rows[0].payload);
  assert.deepEqual(visit.payload, { domain: "example.org", url: "https://example.org/article", title: "Synthetic & article" });
  assert.equal(visit.kind, "web_visit");
  assert.equal(visit.event_id, f.options.eventId);
  assert.equal(visit.started_at, "2026-01-01T00:00:00.000Z");
  assert.equal("tabId" in visit || "windowId" in visit, false);
  assert.doesNotMatch(rows[0].payload, /discard|fragment|&amp;/);
  assert.equal((await enqueueSanitizedVisit(f.db, () => raw, f.options)).status, "duplicate");
  assert.equal((await enqueueSanitizedVisit(f.db, () => ({ url: "https://example.org/other" }), f.options)).status, "conflict");
  f.fence.dispose(); f.db.close();
});

test("copying an eligible observation cannot forge its local identity", async () => {
  const f = await setup(); let reads = 0;
  await assert.rejects(enqueueSanitizedVisit(f.db, () => { reads++; return {}; },
    { ...f.options, observation: { ...f.options.observation } }));
  assert.equal(reads, 0);
  assert.equal((await snapshot(f.db, stamp, limits, f.epoch)).items.length, 0);
  f.fence.dispose(); f.db.close();
});

test("expired, denied, malformed or private context never requests metadata", async () => {
  for (const change of [{ allowed: async () => false }, { expiresAtMs: stamp }, { issuedAtMs: stamp + 1 },
    { privateState: true }, { sensitivity: "unknown" }, { sourceId: "bad" }, { eventId: "bad" },
    { timezone: "Invalid/Unknown" }, { policyVersion: 0 }, { collectorVersion: "invalid" }, { observation: {} },
    { allowedDomains: [] }, { deniedDomains: Array(1) }]) {
    const f = await setup(); let reads = 0;
    await assert.rejects(enqueueSanitizedVisit(f.db, () => { reads++; return {}; }, { ...f.options, ...change }));
    assert.equal(reads, 0);
    assert.equal((await snapshot(f.db, stamp, limits, f.epoch)).items.length, 0);
    f.fence.dispose(); f.db.close();
  }
});

test("expiry or observed rollback while reading metadata leaves no visit", async () => {
  for (const next of [stamp - 1, stamp + 600_000]) {
    const f = await setup(); let now = stamp;
    await assert.rejects(enqueueSanitizedVisit(f.db, () => { now = next; return { url: "https://example.org/article" }; },
      { ...f.options, clock: () => now }));
    assert.equal((await snapshot(f.db, stamp, limits, f.epoch)).items.length, 0);
    f.fence.dispose(); f.db.close();
  }
});

test("denied domain, sensitive path and unsafe title never reach the queue", async () => {
  const f = await setup();
  for (const raw of [{ url: "https://unknown.example/article" }, { url: "https://example.org/login" },
    { url: "https://example.org/article", title: "password=synthetic" }]) {
    await assert.rejects(enqueueSanitizedVisit(f.db, () => raw, f.options));
  }
  assert.equal((await snapshot(f.db, stamp, limits, f.epoch)).items.length, 0);
  f.fence.dispose(); f.db.close();
});

test("lifecycle change during metadata access or IndexedDB write leaves no visit", async () => {
  for (const duringWrite of [false, true]) {
    const f = await setup();
    if (duringWrite) {
      const original = IDBObjectStore.prototype.add;
      mock.method(IDBObjectStore.prototype, "add", function (...args) {
        const request = original.apply(this, args); if (this.name === "items") f.changed.fire(); return request;
      });
    }
    await assert.rejects(enqueueSanitizedVisit(f.db, () => { if (!duringWrite) f.changed.fire(); return { url: "https://example.org/article" }; }, f.options));
    assert.equal((await snapshot(f.db, stamp, limits, f.epoch)).items.length, 0);
    f.fence.dispose(); f.db.close(); mock.restoreAll();
  }
});
