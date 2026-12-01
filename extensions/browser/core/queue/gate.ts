/** Local race guard only; callers must verify owner consent and policy separately. */
import { requestResult, transactionDone } from "./storageDb.ts";
import { transaction } from "./storage.ts";
import { validMarker } from "./refs.ts";
import type { Meta, QueueOptions } from "./storage.ts";

const MAX = Number.MAX_SAFE_INTEGER;
const validCounter = (value: unknown): value is number =>
  typeof value === "number" && Number.isSafeInteger(value) && value >= 0;

/** Reading this number is not proof of permission to activate the queue. */
export async function queueRevision(db: IDBDatabase): Promise<number> {
  const tx = db.transaction("meta", "readonly");
  const done = transactionDone(tx);
  void done.catch(() => {});
  const raw: unknown = await requestResult(tx.objectStore("meta").get("state"));
  await done;
  if (raw === undefined) return 0;
  if (!raw || typeof raw !== "object") throw new Error("Queue unavailable");
  const revision = (raw as Partial<Meta>).revocations;
  if (revision === undefined && (raw as Partial<Meta>).epoch === undefined) return 0;
  if (!validCounter(revision) || revision === MAX) throw new Error("Queue unavailable");
  return revision;
}

/** Call only after independently validating fresh owner authorization. */
export async function authorizeQueue(db: IDBDatabase, now: number, options: QueueOptions, revision: number): Promise<string> {
  return transaction(db, now, options, async (_store, meta) => {
    if (!validCounter(revision) || revision === MAX || meta.revocations !== revision) throw new Error();
    if (meta.epoch === null) meta.epoch = crypto.randomUUID();
    return meta.epoch;
  });
}

/** Logically clear queued items and invalidate old epochs even if the clock is wrong. */
export async function revokeQueue(db: IDBDatabase): Promise<number> {
  const tx = db.transaction(["items", "meta"], "readwrite");
  const done = transactionDone(tx);
  void done.catch(() => {});
  try {
    const metaStore = tx.objectStore("meta");
    const raw: unknown = await requestResult(metaStore.get("state"));
    const record = !!raw && typeof raw === "object" && !Array.isArray(raw);
    const old = record ? raw as Partial<Meta> : {};
    const initial = raw === undefined;
    const counter = (value: unknown) => validCounter(value) ? value : 0;
    const last = validCounter(old.last) ? old.last : initial ? 0 : MAX;
    const previous = validCounter(old.revocations) ? old.revocations
      : initial || (record && old.revocations === undefined && old.epoch === undefined) ? 0 : MAX;
    const revocations = Math.min(MAX, previous + 1);
    const delivery = initial ? null : old.deliveryVersion === 2 && validMarker(old.delivery, old.deliveryRefs) ? old.delivery : "blocked";
    tx.objectStore("items").clear();
    metaStore.put({ last, expired: counter(old.expired), overflow: counter(old.overflow),
      rejected: counter(old.rejected), epoch: null, revocations, deliveryVersion: 2, delivery, deliveryRefs: null }, "state");
    await done;
    return revocations;
  } catch {
    try { tx.abort(); } catch { /* It may already have aborted. */ }
    await done.catch(() => {});
    throw new Error("Queue unavailable");
  }
}
