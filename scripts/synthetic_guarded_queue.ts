/** Test-only IndexedDB rollback check in the disposable MV3 worker. */
import { openQueue } from "../extensions/browser/core/queue/storageDb.ts";
import { authorizeQueue } from "../extensions/browser/core/queue/gate.ts";
import { snapshot } from "../extensions/browser/core/queue/storage.ts";
import { startLifecycleFence } from "../extensions/browser/core/activity/lifecycle.ts";
import { enqueueObserved } from "../extensions/browser/core/activity/enqueueObserved.ts";

const event = () => {
  const listeners = new Set<() => void>();
  return { addListener: (fn: () => void) => listeners.add(fn), removeListener: (fn: () => void) => listeners.delete(fn),
    fire: () => { for (const fn of listeners) fn(); } };
};

export async function guardedAbortSmoke(): Promise<void> {
  const changed = event(), controller = new AbortController(), limits = { maxBytes: 4000, maxAgeMs: 1000 };
  const browser = { tabs: { onActivated: event(), onUpdated: changed, onRemoved: event(), onReplaced: event() },
    windows: { onFocusChanged: event() }, idle: { onStateChanged: event() },
    permissions: { onRemoved: event(), contains: async () => true }, runtime: { onSuspend: event() } };
  const allowed = async () => true, fence = await startLifecycleFence(browser, controller.signal, allowed);
  if (!fence) throw new Error("Synthetic fence unavailable");
  const db = await openQueue(indexedDB, "synthetic-guarded-mv3"), epoch = await authorizeQueue(db, 100, limits, 0);
  let revision = fence.snapshot(), now = 100, phase = "lifecycle";
  const original = IDBObjectStore.prototype.add;
  if (!revision) throw new Error("Synthetic revision unavailable");
  try {
    IDBObjectStore.prototype.add = function (...args) {
      const request = original.apply(this, args);
      if (this.name === "items") { if (phase === "lifecycle") changed.fire(); else now = 600_100; }
      return request;
    };
    let failed = false;
    try { await enqueueObserved(db, { id: "synthetic", payload: "synthetic only" },
      { signal: controller.signal, allowed, fence, revision, limits, epoch, clock: () => now, expiresAtMs: 600_100 }); } catch { failed = true; }
    if (!failed || !revision.signal.aborted || (await snapshot(db, 100, limits, epoch)).items.length) throw new Error("Synthetic rollback failed");
    revision = fence.snapshot(); phase = "expiry"; failed = false;
    if (!revision) throw new Error("Synthetic revision unavailable");
    try { await enqueueObserved(db, { id: "synthetic", payload: "synthetic only" },
      { signal: controller.signal, allowed, fence, revision, limits, epoch, clock: () => now, expiresAtMs: 600_100 }); } catch { failed = true; }
    if (!failed || (await snapshot(db, 100, limits, epoch)).items.length) throw new Error("Synthetic expiry rollback failed");
  } finally {
    IDBObjectStore.prototype.add = original;
    fence.dispose();
    db.close();
  }
}
