/** A durable marker; releasing it requires proof no request was dispatched. */
import { matchBatch } from "./match.ts";
import { requireEpoch, transaction } from "./storage.ts";
import type { QueueOptions } from "./storage.ts";
import type { QueueItem } from "./storageScan.ts";

export async function claimDelivery(db: IDBDatabase, sent: QueueItem[], now: number,
  options: QueueOptions, epoch: string): Promise<string> {
  return transaction(db, now, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (meta.delivery !== null) throw new Error();
    await matchBatch(store, sent);
    const claim = crypto.randomUUID();
    meta.delivery = claim;
    return claim;
  });
}

/** The trusted caller may use this only when it knows dispatch did not occur. */
export async function releaseUnsent(db: IDBDatabase, claim: string, now: number, options: QueueOptions): Promise<void> {
  await transaction(db, now, options, async (_store, meta) => {
    if (typeof claim !== "string" || claim === "blocked" || meta.delivery !== claim) throw new Error();
    meta.delivery = null;
  });
}
