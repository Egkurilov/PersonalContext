/** Dormant boundary; input must already be sanitized by a trusted caller. */
import { permitted } from "../../../../frontend/src/ingestRetryWait.ts";
import { enqueue } from "../queue/storage.ts";
import type { QueueOptions } from "../queue/storage.ts";
import type { LifecycleFence, LifecycleRevision } from "./lifecycle.ts";

type Options = { signal: AbortSignal; allowed: (signal: AbortSignal) => Promise<boolean>; fence: LifecycleFence;
  revision: LifecycleRevision; limits: QueueOptions; epoch: string; now: number };

export async function enqueueObserved(db: IDBDatabase, input: { id: string; payload: string }, options: Options):
  Promise<{ status: "added" | "duplicate" | "conflict"; overflow: number }> {
  try {
    if (!(options.signal instanceof AbortSignal) || !(options.revision.signal instanceof AbortSignal)
      || options.signal.aborted || options.revision.signal.aborted || typeof options.allowed !== "function"
      || !options.fence.valid(options.revision)) throw new Error();
    const signal = AbortSignal.any([options.signal, options.revision.signal, AbortSignal.timeout(5_000)]);
    if (!await permitted(options.allowed, signal) || signal.aborted || !options.fence.valid(options.revision)) throw new Error();
    return await enqueue(db, input, options.now, options.limits, options.epoch, signal);
  } catch { throw new Error("Queue unavailable"); }
}
