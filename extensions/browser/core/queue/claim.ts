/** A durable marker; releasing it requires proof no request was dispatched. */
import { matchBatch, requireUnexpired } from "./match.ts";
import { requireEpoch, transaction } from "./storage.ts";
import { makeRefs } from "./refs.ts";
import type { QueueOptions } from "./storage.ts";
import type { QueueItem } from "./storageScan.ts";

export async function claimDelivery(db: IDBDatabase, sent: QueueItem[], now: number,
  options: QueueOptions, epoch: string, clock: () => number): Promise<string> {
  const items = await transaction(db, now, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (meta.delivery !== null) throw new Error();
    const items = await matchBatch(store, sent);
    requireUnexpired(items, now, options.maxAgeMs);
    return items;
  });
  const encoder = new TextEncoder();
  if (items.reduce((size, item) => size + encoder.encode(item.payload).byteLength + 1, 1) > 1024 * 1024) {
    throw new Error("Queue unavailable");
  }
  const refs = await makeRefs(items, items.map(() => "unknown"));
  let observed: number;
  try { observed = clock(); } catch { throw new Error("Queue unavailable"); }
  return transaction(db, observed, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (meta.delivery !== null) throw new Error();
    await matchBatch(store, items);
    requireUnexpired(items, observed, options.maxAgeMs);
    const claim = crypto.randomUUID();
    meta.delivery = claim;
    meta.deliveryRefs = refs;
    return claim;
  });
}

/** The trusted caller may use this only when it knows dispatch did not occur. */
export async function releaseUnsent(db: IDBDatabase, claim: string, now: number, options: QueueOptions): Promise<void> {
  await transaction(db, now, options, async (_store, meta) => {
    if (typeof claim !== "string" || claim === "blocked" || meta.delivery !== claim) throw new Error();
    meta.delivery = null;
    meta.deliveryRefs = null;
  });
}
