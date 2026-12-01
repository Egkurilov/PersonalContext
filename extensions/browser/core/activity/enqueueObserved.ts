/** Dormant boundary; input must already be sanitized by a trusted caller. */
import { permitted } from "../../../../frontend/src/ingestRetryWait.ts";
import { enqueue } from "../queue/storage.ts";
import type { QueueOptions } from "../queue/storage.ts";
import type { LifecycleFence, LifecycleRevision } from "./lifecycle.ts";

type Options = { signal: AbortSignal; allowed: (signal: AbortSignal) => Promise<boolean>; fence: LifecycleFence;
  revision: LifecycleRevision; limits: QueueOptions; epoch: string; clock: () => number; expiresAtMs: number };

export async function enqueueObserved(db: IDBDatabase, input: { id: string; payload: string }, options: Options):
  Promise<{ status: "added" | "duplicate" | "conflict"; overflow: number }> {
  try {
    const { signal: ownerSignal, revision, fence, allowed, clock, expiresAtMs: expiry, epoch } = options;
    const limits = { maxBytes: options.limits.maxBytes, maxAgeMs: options.limits.maxAgeMs };
    const valid = fence.valid.bind(fence);
    if (!(ownerSignal instanceof AbortSignal) || !(revision.signal instanceof AbortSignal)
      || ownerSignal.aborted || revision.signal.aborted || typeof allowed !== "function"
      || typeof clock !== "function" || !valid(revision)) throw new Error();
    let last = clock();
    if (!Number.isSafeInteger(last) || last < 0 || !Number.isSafeInteger(expiry) || expiry <= last) throw new Error();
    const signal = AbortSignal.any([ownerSignal, revision.signal, AbortSignal.timeout(Math.min(5_000, expiry - last))]);
    const guard = (): boolean => {
      const current = clock();
      if (!Number.isSafeInteger(current) || current < last || current >= expiry || signal.aborted
        || !valid(revision)) return false;
      last = current;
      return true;
    };
    if (!await permitted(allowed, signal) || !guard()) throw new Error();
    const item = { id: input.id, payload: input.payload };
    if (typeof item.id !== "string" || typeof item.payload !== "string") throw new Error();
    return await enqueue(db, item, last, limits, epoch, signal, guard);
  } catch { throw new Error("Queue unavailable"); }
}
