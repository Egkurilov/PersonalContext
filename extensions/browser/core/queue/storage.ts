/** Dormant storage only. Caller must independently authorize and sanitize metadata. */
import { requestResult, transactionDone, visit } from "./storageDb.ts";
import { byteSize, clean, MAX_ITEM_BYTES, validItem } from "./storageScan.ts";
import type { QueueItem } from "./storageScan.ts";
import { forgetRetryable, validMarker } from "./refs.ts";
import type { DeliveryRef } from "./refs.ts";

const MAX_BYTES = 100 * 1024 * 1024;
const MAX_AGE = 7 * 24 * 60 * 60 * 1000;
export type QueueOptions = { maxBytes: number; maxAgeMs: number };
export type Meta = { last: number; expired: number; overflow: number; rejected: number; epoch: string | null;
  revocations: number; deliveryVersion: 2; delivery: string | null; deliveryRefs: DeliveryRef[] | null };

function validOptions(now: number, options: QueueOptions): boolean {
  return Number.isSafeInteger(now) && now >= 0 && !!options
    && Number.isSafeInteger(options.maxBytes) && options.maxBytes > 0 && options.maxBytes <= MAX_BYTES
    && Number.isSafeInteger(options.maxAgeMs) && options.maxAgeMs > 0 && options.maxAgeMs <= MAX_AGE;
}

export async function transaction<T>(db: IDBDatabase, now: number, options: QueueOptions,
  operation: (store: IDBObjectStore, meta: Meta) => Promise<T>, signal?: AbortSignal, guard?: () => boolean): Promise<T> {
  if (!validOptions(now, options) || (signal !== undefined && (!(signal instanceof AbortSignal) || signal.aborted))
    || (guard !== undefined && typeof guard !== "function")) throw new Error("Queue unavailable");
  const tx = db.transaction(["items", "meta"], "readwrite");
  const done = transactionDone(tx);
  void done.catch(() => {});
  const cancel = (): void => { try { tx.abort(); } catch { /* Commit may already have completed. */ } };
  signal?.addEventListener("abort", cancel, { once: true });
  if (signal?.aborted) cancel();
  try {
    const metaStore = tx.objectStore("meta");
    const old: unknown = await requestResult(metaStore.get("state"));
    const meta: Meta = old === undefined ? { last: now, expired: 0, overflow: 0, rejected: 0, epoch: null,
      revocations: 0, deliveryVersion: 2, delivery: null, deliveryRefs: null } : old as Meta;
    if (meta && meta.rejected === undefined) meta.rejected = 0;
    if (meta && meta.epoch === undefined && meta.revocations === undefined) {
      meta.epoch = null;
      meta.revocations = 0;
    }
    if (!meta || !Number.isSafeInteger(meta.last) || meta.last > now || meta.last < 0
      || !Number.isSafeInteger(meta.expired) || meta.expired < 0
      || !Number.isSafeInteger(meta.overflow) || meta.overflow < 0
      || !Number.isSafeInteger(meta.rejected) || meta.rejected < 0
      || !Number.isSafeInteger(meta.revocations) || meta.revocations < 0
      || meta.deliveryVersion !== 2 || !validMarker(meta.delivery, meta.deliveryRefs)
      || !(meta.epoch === null || (typeof meta.epoch === "string"
        && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(meta.epoch)))) throw new Error();
    const result = await operation(tx.objectStore("items"), meta);
    if (signal?.aborted || (guard !== undefined && guard() !== true)) throw new Error();
    if (!Number.isSafeInteger(meta.expired) || !Number.isSafeInteger(meta.overflow) || !Number.isSafeInteger(meta.rejected)) throw new Error();
    meta.last = now;
    metaStore.put(meta, "state");
    await done;
    return result;
  } catch {
    try { tx.abort(); } catch { /* It may already have aborted. */ }
    await done.catch(() => {});
    throw new Error("Queue unavailable");
  } finally {
    signal?.removeEventListener("abort", cancel);
  }
}

export async function enqueue(db: IDBDatabase, input: { id: string; payload: string }, now: number,
  options: QueueOptions, epoch: string, signal?: AbortSignal, guard?: () => boolean): Promise<{ status: "added" | "duplicate" | "conflict"; overflow: number }> {
  return transaction(db, now, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    const item: QueueItem = { id: input?.id, payload: input?.payload, created: now, generation: crypto.randomUUID() };
    if (!validItem(item) || byteSize(item) > MAX_ITEM_BYTES || byteSize(item) > options.maxBytes) throw new Error();
    const onRemove = (item: QueueItem) => forgetRetryable(meta, item);
    const before = await clean(store, now, options.maxAgeMs, options.maxBytes, 0, onRemove);
    meta.expired += before.expired;
    meta.overflow += before.overflow;
    const existing: unknown = await requestResult(store.get(item.id));
    if (existing !== undefined) {
      if (!validItem(existing)) throw new Error();
      return { status: existing.payload === item.payload ? "duplicate" : "conflict", overflow: before.overflow };
    }
    const extra = await clean(store, now, options.maxAgeMs, options.maxBytes, byteSize(item), onRemove);
    meta.expired += extra.expired;
    meta.overflow += extra.overflow;
    store.add(item);
    return { status: "added", overflow: before.overflow + extra.overflow };
  }, signal, guard);
}

export function requireEpoch(meta: Meta, epoch: string): void {
  if (typeof epoch !== "string" || meta.epoch === null || epoch !== meta.epoch) throw new Error();
}

export async function snapshot(db: IDBDatabase, now: number, options: QueueOptions, epoch: string): Promise<{
  items: QueueItem[]; expired: number; expiredTotal: number; overflowTotal: number; rejectedTotal: number;
}> {
  return transaction(db, now, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    const removed = await clean(store, now, options.maxAgeMs, options.maxBytes, 0, (item) => forgetRetryable(meta, item));
    meta.expired += removed.expired;
    meta.overflow += removed.overflow;
    const items: QueueItem[] = [];
    await visit(store, (cursor) => {
      const item: unknown = cursor.value;
      if (!validItem(item)) throw new Error();
      if (items.length < 100) items.push(item);
    });
    return { items, expired: removed.expired, expiredTotal: meta.expired, overflowTotal: meta.overflow, rejectedTotal: meta.rejected };
  });
}
