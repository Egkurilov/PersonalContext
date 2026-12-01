/** Dormant same-host delivery; the caller owns consent and cancellation. */
import { sendIngestBatchWithRetry } from "../../../../frontend/src/ingestRetry.ts";
import { permitted } from "../../../../frontend/src/ingestRetryWait.ts";
import { applyOutcome } from "./ack.ts";
import { claimDelivery, releaseUnsent } from "./claim.ts";
import { prepareBatch } from "./deliveryBatch.ts";
import { requireEpoch, snapshot, transaction } from "./storage.ts";
import { active, blocked, devicePattern, tokenPattern } from "./runtime.ts";
import type { Delivery, Options } from "./runtime.ts";

export async function deliverQueue(db: IDBDatabase, options: Options): Promise<Delivery> {
  let name = "", dispatched = false, owned = false, claim: string | undefined;
  try {
    name = db.name;
    if (active.has(name) || !(options.signal instanceof AbortSignal)
      || typeof options.allowed !== "function" || typeof options.clock !== "function"
      || !devicePattern.test(options.device) || !tokenPattern.test(options.token)) throw new Error();
    active.add(name);
    owned = true;
    const signal = AbortSignal.any([options.signal, AbortSignal.timeout(120_000)]);
    if (!await permitted(options.allowed, signal) || signal.aborted) throw new Error();
    const queued = await snapshot(db, options.clock(), options.limits, options.epoch);
    if (blocked.has(name)) {
      const marker = await transaction(db, options.clock(), options.limits, async (_store, meta) => {
        requireEpoch(meta, options.epoch);
        return meta.delivery;
      });
      if (marker !== null) throw new Error();
      blocked.delete(name);
    }
    if (signal.aborted) throw new Error();
    if (!queued.items.length) return { kind: "empty" };
    const batch = prepareBatch(queued.items, options.device);
    if (signal.aborted) throw new Error();
    claim = await claimDelivery(db, batch.selected, options.clock(), options.limits, options.epoch, options.clock);
    if (signal.aborted) throw new Error();
    dispatched = true;
    const response = await sendIngestBatchWithRetry(options.device, options.token, batch.events,
      { signal, allowed: options.allowed, target: "extension-loopback", maxAttempts: 1 });
    if (!await permitted(options.allowed, signal) || signal.aborted) throw new Error();
    const result = await applyOutcome(db, batch.selected, response, options.clock(), options.limits, options.epoch, claim, true);
    if (result.unconfirmed || result.conflicts) blocked.add(name);
    return { kind: "applied", ...result };
  } catch {
    if (claim && !dispatched) {
      try { await releaseUnsent(db, claim, options.clock(), options.limits); } catch { blocked.add(name); }
    }
    if (dispatched) blocked.add(name);
    throw new Error("Queue delivery unavailable");
  } finally {
    if (owned) active.delete(name);
  }
}
