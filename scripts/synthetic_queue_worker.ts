/** Test-only MV3 worker for a disposable extension and synthetic event. */
import { openQueue } from "../extensions/browser/core/queue/storageDb.ts";
import { enqueue, snapshot } from "../extensions/browser/core/queue/storage.ts";
import { authorizeQueue } from "../extensions/browser/core/queue/gate.ts";
import { deliverQueue } from "../extensions/browser/core/queue/delivery.ts";
import { pendingBatch } from "../extensions/browser/core/queue/pending.ts";
import { confirmPending } from "../extensions/browser/core/queue/confirm.ts";
import { guardedAbortSmoke } from "./synthetic_guarded_queue.ts";
import { sanitizeWeb } from "../frontend/src/browserSanitizer/web.ts";

const device = "22222222-2222-4222-8222-222222222222", token = "s".repeat(43);
const event = { event_id: "11111111-1111-4111-8111-111111111111", device_id: device, payload: {} };
const limits = { maxBytes: 4000, maxAgeMs: 600_000 }, clock = () => Date.now();
const originalFetch = globalThis.fetch;

async function exercise(action: string): Promise<string> {
  const db = await openQueue(indexedDB, "synthetic-mv3-confirmation");
  try {
    let { epoch, committed, requests = [] } = await chrome.storage.local.get(["epoch", "committed", "requests"]);
    if (action === "setup") {
      await guardedAbortSmoke();
      const clean = sanitizeWeb({ url: "https://example.org/article?synthetic=discard", title: "Synthetic &amp; article" },
        { allowedDomains: ["example.org"], deniedDomains: [], private: false, sensitivity: "ordinary" });
      if (clean?.url !== "https://example.org/article" || clean.title !== "Synthetic & article") throw new Error();
      epoch = await authorizeQueue(db, clock(), limits, 0);
      await enqueue(db, { id: event.event_id, payload: JSON.stringify(event) }, clock(), limits, epoch);
      await chrome.storage.local.set({ epoch, committed: false, requests: [] });
    }
    if (typeof epoch !== "string") throw new Error();
    const options = { epoch, device, token, signal: new AbortController().signal, allowed: async () => true, limits, clock };
    if (action === "setup" || action === "finish") {
      globalThis.fetch = async (target, init) => {
        const path = new URL(String(target)).pathname;
        if (JSON.stringify(JSON.parse(String(init?.body))) !== JSON.stringify([event])) throw new Error();
        const headers = new Headers(init?.headers);
        if (headers.get("X-Device-Id") !== device || headers.get("Authorization") !== `Bearer ${token}`) throw new Error();
        const state = await chrome.storage.local.get(["committed", "requests"]);
        requests = [...state.requests, path];
        if (path === "/api/v1/ingest/batch") {
          await chrome.storage.local.set({ committed: true, requests });
          throw new Error("synthetic response lost");
        }
        if (path !== "/api/v1/ingest/confirm" || state.committed !== true) throw new Error();
        await chrome.storage.local.set({ requests });
        return new Response(JSON.stringify({ confirmed: [true] }), { headers: { "Content-Type": "application/json" } });
      };
    }
    if (action === "setup") {
      let failed = false;
      try { await deliverQueue(db, options); } catch { failed = true; }
      if (!failed) throw new Error();
    }
    if (action === "setup" || action === "probe") {
      const batch = await pendingBatch(db, clock(), limits, epoch, clock);
      if (batch.states.join() !== "unknown" || batch.items[0]?.id !== event.event_id) throw new Error();
      if ((await chrome.storage.local.get("committed")).committed !== true) throw new Error();
    }
    if (action === "finish") {
      if (!committed) throw new Error();
      const result = await confirmPending(db, options);
      if (result.confirmed !== 1 || result.unknown !== 0 || (await snapshot(db, clock(), limits, epoch)).items.length) throw new Error();
      const observed = (await chrome.storage.local.get("requests")).requests;
      if (observed.join() !== "/api/v1/ingest/batch,/api/v1/ingest/confirm") throw new Error();
    }
    if (!["setup", "probe", "finish"].includes(action)) throw new Error();
    return "PASS";
  } finally {
    globalThis.fetch = originalFetch;
    db.close();
  }
}

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (sender.id !== chrome.runtime.id || sender.url !== chrome.runtime.getURL("synthetic.html")) return false;
  void exercise(message?.action).then(reply, () => reply("FAIL"));
  return true;
});
