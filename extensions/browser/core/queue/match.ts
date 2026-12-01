import { requestResult } from "./storageDb.ts";
import { validItem } from "./storageScan.ts";
import type { QueueItem } from "./storageScan.ts";

/** Copy and verify every queued item while the caller owns the transaction. */
export async function matchBatch(store: IDBObjectStore, sent: QueueItem[]): Promise<QueueItem[]> {
  if (!Array.isArray(sent) || sent.length < 1 || sent.length > 100) throw new Error();
  const items = sent.map((item) => {
    if (!validItem(item)) throw new Error();
    return { id: item.id, payload: item.payload, created: item.created, generation: item.generation };
  });
  if (new Set(items.map((item) => item.id)).size !== items.length) throw new Error();
  for (const item of items) {
    const current: unknown = await requestResult(store.get(item.id));
    if (!validItem(current) || current.id !== item.id || current.payload !== item.payload
      || current.created !== item.created || current.generation !== item.generation) throw new Error();
  }
  return items;
}

export function requireUnexpired(items: QueueItem[], now: number, maxAgeMs: number): void {
  if (!Number.isSafeInteger(now) || items.some((item) => item.created > now || now - item.created >= maxAgeMs)) throw new Error();
}
