/** Apply a validated response only to the exact immutable queued batch. */
import { classifyOutcome } from "./outcome.ts";
import { requestResult } from "./storageDb.ts";
import { transaction } from "./storage.ts";
import type { QueueOptions } from "./storage.ts";
import { validItem } from "./storageScan.ts";
import type { QueueItem } from "./storageScan.ts";

export async function applyOutcome(db: IDBDatabase, sent: QueueItem[], response: unknown, now: number,
  options: QueueOptions): Promise<{ confirmed: number; permanent: number; unconfirmed: number;
    conflicts: number; rejectedTotal: number }> {
  let items: QueueItem[];
  try {
    if (!Array.isArray(sent) || sent.length < 1 || sent.length > 100) throw new Error();
    items = sent.map((item) => {
      if (!validItem(item)) throw new Error();
      return { id: item.id, payload: item.payload, created: item.created, generation: item.generation };
    });
    if (new Set(items.map((item) => item.id)).size !== items.length) throw new Error();
  } catch { throw new Error("Queue unavailable"); }
  const outcome = classifyOutcome(response, items.length);
  if (!outcome) throw new Error("Queue unavailable");
  return transaction(db, now, options, async (store, meta) => {
    for (const item of items) {
      const current: unknown = await requestResult(store.get(item.id));
      if (!validItem(current) || current.id !== item.id || current.payload !== item.payload
        || current.created !== item.created || current.generation !== item.generation) throw new Error();
    }
    for (const index of [...outcome.confirmed, ...outcome.permanent]) store.delete(items[index].id);
    meta.rejected += outcome.permanent.length;
    return { confirmed: outcome.confirmed.length, permanent: outcome.permanent.length,
      unconfirmed: outcome.unconfirmed.length, conflicts: outcome.conflicts.length, rejectedTotal: meta.rejected };
  });
}
