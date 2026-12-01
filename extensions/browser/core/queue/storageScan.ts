import { visit } from "./storageDb.ts";

export type QueueItem = { id: string; payload: string; created: number; generation: string };
export const MAX_ITEM_BYTES = 1024 * 1024;
const encoder = new TextEncoder();

export function validItem(value: unknown): value is QueueItem {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const item = value as QueueItem;
  return Object.keys(item).sort().join(",") === "created,generation,id,payload" && typeof item.id === "string"
    && /^[A-Za-z0-9_-]{1,64}$/.test(item.id) && typeof item.payload === "string"
    && typeof item.generation === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(item.generation)
    && Number.isSafeInteger(item.created) && item.created >= 0
    && encoder.encode(item.payload).byteLength <= MAX_ITEM_BYTES;
}

/** Limit the serialized record size; IndexedDB implementation overhead is separate. */
export const byteSize = (item: QueueItem): number => encoder.encode(JSON.stringify(item)).byteLength;

export async function clean(store: IDBObjectStore, now: number, age: number, cap: number, reserve: number,
  onRemove: (item: QueueItem) => void): Promise<{
  expired: number; overflow: number;
}> {
  let bytes = 0, expired = 0, overflow = 0;
  await visit(store, (cursor) => {
    const item: unknown = cursor.value;
    if (!validItem(item) || item.created > now) throw new Error();
    if (now - item.created >= age) { onRemove(item); cursor.delete(); expired++; }
    else bytes += byteSize(item);
  });
  if (bytes + reserve > cap) {
    await visit(store, (cursor) => {
      const item: unknown = cursor.value;
      if (!validItem(item)) throw new Error();
      if (bytes + reserve > cap) { bytes -= byteSize(item); overflow++; onRemove(item); cursor.delete(); }
    });
  }
  return { expired, overflow };
}
