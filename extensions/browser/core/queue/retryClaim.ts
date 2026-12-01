/** Transition only a completed unconfirmed response into one durable retry. */
import { matchBatch, requireUnexpired } from "./match.ts";
import { equalRefs, makeRefs } from "./refs.ts";
import { requireEpoch, transaction } from "./storage.ts";
import type { QueueOptions } from "./storage.ts";
import type { QueueItem } from "./storageScan.ts";

export async function beginRetry(db: IDBDatabase, sent: QueueItem[], claim: string, now: number,
  options: QueueOptions, epoch: string, clock: () => number): Promise<string> {
  const items = await transaction(db, now, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (meta.delivery !== claim || !meta.deliveryRefs || meta.deliveryRefs.some((ref) => ref.state !== "retryable")) throw new Error();
    const matched = await matchBatch(store, sent);
    requireUnexpired(matched, now, options.maxAgeMs);
    return matched;
  });
  const expected = await makeRefs(items, items.map(() => "retryable"));
  let observed: number;
  try { observed = clock(); } catch { throw new Error("Queue unavailable"); }
  return transaction(db, observed, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (meta.delivery !== claim || !equalRefs(meta.deliveryRefs, expected)) throw new Error();
    await matchBatch(store, items);
    requireUnexpired(items, observed, options.maxAgeMs);
    const next = crypto.randomUUID();
    meta.delivery = next;
    meta.deliveryRefs = expected.map((ref) => ({ ...ref, state: "retrying" }));
    return next;
  });
}

/** Use only before the retry transport has been invoked. */
export async function cancelUnsentRetry(db: IDBDatabase, sent: QueueItem[], claim: string, now: number,
  options: QueueOptions, epoch: string): Promise<void> {
  const expected = await makeRefs(sent, sent.map(() => "retrying"));
  await transaction(db, now, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (meta.delivery !== claim || !equalRefs(meta.deliveryRefs, expected)) throw new Error();
    await matchBatch(store, sent);
    meta.delivery = crypto.randomUUID();
    meta.deliveryRefs = expected.map((ref) => ({ ...ref, state: "retryable" }));
  });
}
