/** Test-only MV3 worker: isolated synthetic fixture and real loopback server. */
import { openQueue } from "../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../extensions/browser/core/queue/storage.ts";
import { authorizeQueue } from "../extensions/browser/core/queue/gate.ts";
import { deliverQueue } from "../extensions/browser/core/queue/delivery.ts";
import { pendingBatch } from "../extensions/browser/core/queue/pending.ts";
import { confirmPending } from "../extensions/browser/core/queue/confirm.ts";
import { syntheticLiveVisit } from "./synthetic_live_visit.ts";

const limits = { maxBytes: 100_000, maxAgeMs: 600_000 }, clock = () => Date.now();
const realFetch = globalThis.fetch;

async function exercise(action: string, fixture: any): Promise<string> {
  const db = await openQueue(indexedDB, "synthetic-live-mv3-queue");
  try {
    let data = await chrome.storage.local.get(["epoch", "fixture", "requests", "committed"]);
    if (action === "setup") {
      const epoch = await authorizeQueue(db, clock(), limits, 0);
      await syntheticLiveVisit(db, epoch, fixture.events[0], limits, clock);
      const event = fixture.events[1];
      await enqueue(db, { id: event.event_id, payload: JSON.stringify(event) }, clock(), limits, epoch);
      await chrome.storage.local.set({ epoch, fixture, requests: [], committed: false });
      data = await chrome.storage.local.get(["epoch", "fixture", "requests", "committed"]);
    }
    const { epoch } = data, { device, token, events } = data.fixture;
    const options = { epoch, device, token, signal: new AbortController().signal, allowed: async () => true, limits, clock };
    if (action === "setup" || action === "finish") {
      globalThis.fetch = async (target, init) => {
        const path = new URL(String(target)).pathname;
        if (!["/api/v1/ingest/batch", "/api/v1/ingest/confirm"].includes(path)) throw new Error("unexpected path");
        const response = await realFetch(target, init);
        const state = await chrome.storage.local.get("requests");
        const requests = [...state.requests, path];
        if (path.endsWith("/batch")) {
          const value = await response.json();
          if (response.status !== 200 || JSON.stringify(value.results.sort()) !== '["accepted","rejected"]') throw new Error("batch response");
          await chrome.storage.local.set({ committed: true, requests });
          throw new Error("synthetic response lost");
        }
        await chrome.storage.local.set({ requests });
        return response;
      };
    }
    if (action === "setup") {
      let failed = false;
      try { await deliverQueue(db, options); } catch { failed = true; }
      if (!failed) throw new Error("unexpected delivery");
    }
    if (action === "setup" || action === "probe") {
      const pending = await pendingBatch(db, clock(), limits, epoch, clock);
      if (pending.states.join() !== "unknown,unknown" || (await chrome.storage.local.get("committed")).committed !== true) throw new Error("pending state");
    }
    if (action === "finish") {
      const result = await confirmPending(db, options);
      if (result.confirmed !== 1 || result.unknown !== 1) throw new Error("confirmation");
      const remaining = await snapshot(db, clock(), limits, epoch);
      if (remaining.items.length !== 1 || remaining.items[0].id !== events[1].event_id) throw new Error("remaining event");
      if ((await chrome.storage.local.get("requests")).requests.join() !== "/api/v1/ingest/batch,/api/v1/ingest/confirm") throw new Error("request count");
    }
    if (!["setup", "probe", "finish"].includes(action)) throw new Error("unexpected action");
    return "PASS";
  } finally {
    globalThis.fetch = realFetch;
    db.close();
  }
}

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (sender.id !== chrome.runtime.id || sender.url !== chrome.runtime.getURL("synthetic.html")) return false;
  void exercise(message?.action, message?.fixture).then(reply, (error) => reply(`FAIL:${error.message}`));
  return true;
});
