/** Explicit recovery only after a completed response reported not_committed. */
import { sendIngestBatchWithRetry } from "../../../../frontend/src/ingestRetry.ts";
import { permitted } from "../../../../frontend/src/ingestRetryWait.ts";
import { applyOutcome } from "./ack.ts";
import { prepareBatch } from "./deliveryBatch.ts";
import { pendingBatch } from "./pending.ts";
import { beginRetry, cancelUnsentRetry } from "./retryClaim.ts";
import { active, blocked, devicePattern, tokenPattern } from "./runtime.ts";
import type { Delivery, Options } from "./runtime.ts";
import type { QueueItem } from "./storageScan.ts";

export async function resumeUnconfirmed(db: IDBDatabase, options: Options): Promise<Delivery> {
  let name = "", dispatched = false, owned = false, claim: string | undefined;
  let selected: QueueItem[] = [];
  try {
    name = db.name;
    if (active.has(name) || !(options.signal instanceof AbortSignal)
      || typeof options.allowed !== "function" || typeof options.clock !== "function"
      || !devicePattern.test(options.device) || !tokenPattern.test(options.token)) throw new Error();
    active.add(name);
    owned = true;
    const signal = AbortSignal.any([options.signal, AbortSignal.timeout(120_000)]);
    if (!await permitted(options.allowed, signal) || signal.aborted) throw new Error();
    const pending = await pendingBatch(db, options.clock(), options.limits, options.epoch, options.clock);
    if (pending.states.some((state) => state !== "retryable") || signal.aborted) throw new Error();
    const batch = prepareBatch(pending.items, options.device);
    if (batch.selected.length !== pending.items.length || signal.aborted) throw new Error();
    selected = batch.selected;
    claim = await beginRetry(db, selected, pending.claim, options.clock(), options.limits, options.epoch, options.clock);
    if (signal.aborted) throw new Error();
    dispatched = true;
    const response = await sendIngestBatchWithRetry(options.device, options.token, batch.events,
      { signal, allowed: options.allowed, target: "extension-loopback", maxAttempts: 1 });
    if (!await permitted(options.allowed, signal) || signal.aborted) throw new Error();
    const result = await applyOutcome(db, selected, response, options.clock(), options.limits, options.epoch, claim, true);
    if (result.unconfirmed || result.conflicts) blocked.add(name);
    else blocked.delete(name);
    return { kind: "applied", ...result };
  } catch {
    if (claim && !dispatched) {
      try { await cancelUnsentRetry(db, selected, claim, options.clock(), options.limits, options.epoch); }
      catch { blocked.add(name); }
    }
    if (dispatched) blocked.add(name);
    throw new Error("Queue delivery unavailable");
  } finally {
    if (owned) active.delete(name);
  }
}
