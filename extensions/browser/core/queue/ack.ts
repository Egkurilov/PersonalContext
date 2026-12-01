/** Apply a validated response only to the exact immutable queued batch. */
import { classifyOutcome } from "./outcome.ts";
import { matchBatch, requireUnexpired } from "./match.ts";
import { requireEpoch, transaction } from "./storage.ts";
import { equalRefs, makeRefs, referencesMatch } from "./refs.ts";
import type { DeliveryRef } from "./refs.ts";
import type { QueueOptions } from "./storage.ts";
import type { QueueItem } from "./storageScan.ts";

export async function applyOutcome(db: IDBDatabase, sent: QueueItem[], response: unknown, now: number,
  options: QueueOptions, epoch: string, claim: string, singleAttempt = false): Promise<{ confirmed: number; permanent: number; unconfirmed: number;
    conflicts: number; rejectedTotal: number }> {
  const checked = await transaction(db, now, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (typeof claim !== "string" || claim === "blocked" || meta.delivery !== claim) throw new Error();
    const items = await matchBatch(store, sent);
    if (!referencesMatch(meta.deliveryRefs, items)) throw new Error();
    return { items, refs: meta.deliveryRefs! };
  });
  const hashes = await makeRefs(checked.items, checked.refs.map((ref) => ref.state));
  if (!equalRefs(checked.refs, hashes)) throw new Error("Queue unavailable");
  return transaction(db, now, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (meta.delivery !== claim || !equalRefs(meta.deliveryRefs, checked.refs)) throw new Error();
    const items = await matchBatch(store, checked.items);
    const outcome = classifyOutcome(response, items.length);
    if (!outcome) throw new Error();
    for (const index of [...outcome.confirmed, ...outcome.permanent]) store.delete(items[index].id);
    meta.rejected += outcome.permanent.length;
    if (!outcome.unconfirmed.length && !outcome.conflicts.length) {
      meta.delivery = null;
      meta.deliveryRefs = null;
    } else {
      const unconfirmed = new Set(outcome.unconfirmed), conflicts = new Set(outcome.conflicts);
      meta.deliveryRefs = checked.refs.flatMap<DeliveryRef>((ref, index) => unconfirmed.has(index)
        ? [{ ...ref, state: singleAttempt ? "retryable" as const : "unconfirmed" as const }]
        : conflicts.has(index) ? [{ ...ref, state: "conflict" as const }] : []);
    }
    return { confirmed: outcome.confirmed.length, permanent: outcome.permanent.length,
      unconfirmed: outcome.unconfirmed.length, conflicts: outcome.conflicts.length, rejectedTotal: meta.rejected };
  });
}

/** Confirmation never changes an unknown item into one eligible for retry. */
export async function applyConfirmation(db: IDBDatabase, sent: QueueItem[], confirmed: boolean[], now: number,
  options: QueueOptions, epoch: string, claim: string, clock: () => number, signal: AbortSignal): Promise<{ confirmed: number; unknown: number }> {
  if (!Array.isArray(confirmed) || confirmed.length !== sent.length || !confirmed.every((value) => typeof value === "boolean")) throw new Error();
  const checked = await transaction(db, now, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (signal.aborted || typeof claim !== "string" || claim === "blocked" || meta.delivery !== claim) throw new Error();
    const items = await matchBatch(store, sent);
    requireUnexpired(items, now, options.maxAgeMs);
    if (!referencesMatch(meta.deliveryRefs, items)) throw new Error();
    return { items, refs: meta.deliveryRefs! };
  });
  const hashes = await makeRefs(checked.items, checked.refs.map((ref) => ref.state));
  if (!equalRefs(checked.refs, hashes)) throw new Error();
  const observed = clock();
  return transaction(db, observed, options, async (store, meta) => {
    requireEpoch(meta, epoch);
    if (signal.aborted || meta.delivery !== claim || !equalRefs(meta.deliveryRefs, checked.refs)) throw new Error();
    const items = await matchBatch(store, checked.items);
    requireUnexpired(items, observed, options.maxAgeMs);
    if (signal.aborted) throw new Error();
    for (let index = 0; index < items.length; index++) if (confirmed[index]) store.delete(items[index].id);
    const remaining = checked.refs.filter((_ref, index) => !confirmed[index]);
    meta.deliveryRefs = remaining.length ? remaining : null;
    if (!remaining.length) meta.delivery = null;
    return { confirmed: confirmed.length - remaining.length, unknown: remaining.length };
  });
}
