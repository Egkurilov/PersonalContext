/** Apply a validated response only to the exact immutable queued batch. */
import { classifyOutcome } from "./outcome.ts";
import { matchBatch } from "./match.ts";
import { requireEpoch, transaction } from "./storage.ts";
import type { QueueOptions } from "./storage.ts";
import type { QueueItem } from "./storageScan.ts";

export async function applyOutcome(db: IDBDatabase, sent: QueueItem[], response: unknown, now: number,
  options: QueueOptions, epoch: string, claim: string): Promise<{ confirmed: number; permanent: number; unconfirmed: number;
    conflicts: number; rejectedTotal: number }> {
  return transaction(db, now, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (typeof claim !== "string" || claim === "blocked" || meta.delivery !== claim) throw new Error();
    const items = await matchBatch(store, sent);
    const outcome = classifyOutcome(response, items.length);
    if (!outcome) throw new Error();
    for (const index of [...outcome.confirmed, ...outcome.permanent]) store.delete(items[index].id);
    meta.rejected += outcome.permanent.length;
    if (!outcome.unconfirmed.length && !outcome.conflicts.length) meta.delivery = null;
    return { confirmed: outcome.confirmed.length, permanent: outcome.permanent.length,
      unconfirmed: outcome.unconfirmed.length, conflicts: outcome.conflicts.length, rejectedTotal: meta.rejected };
  });
}
