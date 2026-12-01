/** Test-only synthetic browser visit sent through the real queue boundary. */
import { indexedDB } from "../frontend/node_modules/fake-indexeddb/build/esm/index.js";
import { openQueue } from "../extensions/browser/core/queue/storageDb.ts";
import { authorizeQueue } from "../extensions/browser/core/queue/gate.ts";
import { snapshot } from "../extensions/browser/core/queue/storage.ts";
import { startLifecycleFence } from "../extensions/browser/core/activity/lifecycle.ts";
import { createEligibilityReader } from "../extensions/browser/core/activity/eligibility.ts";
import { enqueueSanitizedVisit } from "../extensions/browser/core/activity/enqueueVisit.ts";

const event = () => ({ addListener() {}, removeListener() {} });
const browser = { tabs: { onActivated: event(), onUpdated: event(), onRemoved: event(), onReplaced: event(),
  query: async () => [{ id: 4, windowId: 8, active: true, incognito: false }] },
  windows: { onFocusChanged: event(), getLastFocused: async () => ({ id: 8, focused: true, state: "normal", type: "normal" }) },
  idle: { onStateChanged: event(), queryState: async () => "active" },
  permissions: { onRemoved: event(), contains: async () => true }, runtime: { onSuspend: event() } };
const controller = new AbortController(), allowed = async () => true, limits = { maxBytes: 16_000, maxAgeMs: 1000 };
const stamp = 1_767_225_600_000, fence = await startLifecycleFence(browser, controller.signal, allowed);
const observation = await createEligibilityReader(browser, fence)(controller.signal, allowed);
const db = await openQueue(indexedDB, "synthetic-server-model"), epoch = await authorizeQueue(db, stamp, limits, 0);
const options = { signal: controller.signal, allowed, fence, revision: fence.snapshot(), limits, epoch, observation,
  clock: () => stamp, issuedAtMs: stamp - 1000, expiresAtMs: stamp + 600_000, policyVersion: 3,
  deviceId: "22222222-2222-4222-8222-222222222222", sourceId: "33333333-3333-4333-8333-333333333333",
  eventId: "11111111-1111-4111-8111-111111111111", timezone: "UTC", collectorVersion: "0.1.0",
  allowedDomains: ["example.org"], deniedDomains: [], privateState: false, sensitivity: "ordinary" };
await enqueueSanitizedVisit(db, () => ({ url: "https://example.org/article?synthetic=discard", title: "Synthetic &amp; article" }), options);
const rows = (await snapshot(db, stamp, limits, epoch)).items;
if (rows.length !== 1) throw new Error("Synthetic visit unavailable");
process.stdout.write(rows[0].payload);
fence.dispose(); db.close();
