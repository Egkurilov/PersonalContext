/** Inspecting a batch is not permission to resend or proof the old sender stopped. */
import { requestResult } from "./storageDb.ts";
import { matchBatch, requireUnexpired } from "./match.ts";
import { equalRefs, makeRefs } from "./refs.ts";
import type { RefState } from "./refs.ts";
import { requireEpoch, transaction } from "./storage.ts";
import type { QueueOptions } from "./storage.ts";
import { validItem } from "./storageScan.ts";
import type { QueueItem } from "./storageScan.ts";

export async function pendingBatch(db: IDBDatabase, now: number, options: QueueOptions, epoch: string, clock: () => number): Promise<{
  claim: string; items: QueueItem[]; states: RefState[];
}> {
  const found = await transaction(db, now, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (!meta.delivery || meta.delivery === "blocked" || !meta.deliveryRefs) throw new Error();
    const items: QueueItem[] = [];
    for (const ref of meta.deliveryRefs) {
      const item: unknown = await requestResult(store.get(ref.id));
      if (!validItem(item) || item.id !== ref.id || item.generation !== ref.generation
        || item.created > now || now - item.created >= options.maxAgeMs) throw new Error();
      items.push(item);
    }
    return { claim: meta.delivery, refs: meta.deliveryRefs, items };
  });
  const computed = await makeRefs(found.items, found.refs.map((ref) => ref.state));
  if (!equalRefs(found.refs, computed)) throw new Error("Queue unavailable");
  let observed: number;
  try { observed = clock(); } catch { throw new Error("Queue unavailable"); }
  await transaction(db, observed, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (meta.delivery !== found.claim || !equalRefs(meta.deliveryRefs, found.refs)) throw new Error();
    await matchBatch(store, found.items);
    requireUnexpired(found.items, observed, options.maxAgeMs);
  });
  return { claim: found.claim, items: found.items, states: found.refs.map((ref) => ref.state) };
}
