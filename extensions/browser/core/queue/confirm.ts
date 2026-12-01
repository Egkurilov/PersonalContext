/** Read-only recovery of exact committed events; unknown never permits replay. */
import { confirmIngestBatch } from "../../../../frontend/src/ingestConfirm.ts";
import { permitted } from "../../../../frontend/src/ingestRetryWait.ts";
import { applyConfirmation } from "./ack.ts";
import { prepareBatch } from "./deliveryBatch.ts";
import { pendingBatch } from "./pending.ts";
import { active, blocked, devicePattern, tokenPattern } from "./runtime.ts";
import type { Options } from "./runtime.ts";

export async function confirmPending(db: IDBDatabase, options: Options): Promise<{ confirmed: number; unknown: number }> {
  let name = "", owned = false;
  try {
    name = db.name;
    if (active.has(name) || !(options.signal instanceof AbortSignal) || typeof options.allowed !== "function"
      || typeof options.clock !== "function" || !devicePattern.test(options.device) || !tokenPattern.test(options.token)) throw new Error();
    active.add(name);
    owned = true;
    const signal = AbortSignal.any([options.signal, AbortSignal.timeout(120_000)]);
    if (!await permitted(options.allowed, signal) || signal.aborted) throw new Error();
    const pending = await pendingBatch(db, options.clock(), options.limits, options.epoch, options.clock);
    if (pending.states.includes("conflict") || signal.aborted) throw new Error();
    const batch = prepareBatch(pending.items, options.device);
    if (batch.selected.length !== pending.items.length || signal.aborted) throw new Error();
    const result = await confirmIngestBatch(options.device, options.token, batch.events, signal);
    if (!await permitted(options.allowed, signal) || signal.aborted) throw new Error();
    const applied = await applyConfirmation(db, batch.selected, result.confirmed, options.clock(), options.limits,
      options.epoch, pending.claim, options.clock, signal);
    if (applied.unknown) blocked.add(name); else blocked.delete(name);
    return applied;
  } catch {
    throw new Error("Queue confirmation unavailable");
  } finally {
    if (owned) active.delete(name);
  }
}
