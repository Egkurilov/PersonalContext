import type { QueueItem } from "./storageScan.ts";

export type RefState = "unknown" | "unconfirmed" | "retryable" | "retrying" | "conflict";
export type DeliveryRef = { id: string; generation: string; hash: string; state: RefState };
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

export function validDelivery(value: unknown): value is string | null {
  return value === null || value === "blocked" || (typeof value === "string" && uuid.test(value));
}

export function validRefs(value: unknown): value is DeliveryRef[] {
  if (!Array.isArray(value) || value.length < 1 || value.length > 100) return false;
  const ids = new Set<string>();
  for (const ref of value) {
    if (!ref || typeof ref !== "object" || Array.isArray(ref) || Object.keys(ref).sort().join(",") !== "generation,hash,id,state"
      || typeof ref.id !== "string" || !/^[A-Za-z0-9_-]{1,64}$/.test(ref.id) || ids.has(ref.id)
      || typeof ref.generation !== "string" || !uuid.test(ref.generation)
      || typeof ref.hash !== "string" || !/^[0-9a-f]{64}$/.test(ref.hash)
      || !(ref.state === "unknown" || ref.state === "unconfirmed" || ref.state === "retryable"
        || ref.state === "retrying" || ref.state === "conflict")) return false;
    ids.add(ref.id);
  }
  return true;
}

export function validMarker(delivery: unknown, refs: unknown): boolean {
  if (!validDelivery(delivery)) return false;
  return delivery === null || delivery === "blocked" ? refs === null : refs === null || validRefs(refs);
}

export function referencesMatch(refs: DeliveryRef[] | null, items: QueueItem[]): boolean {
  return refs !== null && refs.length === items.length
    && refs.every((ref, index) => ref.id === items[index].id && ref.generation === items[index].generation);
}

/** Only a completed single-attempt response permits forgetting an evicted row. */
export function forgetRetryable(meta: { delivery: string | null; deliveryRefs: DeliveryRef[] | null }, item: QueueItem): void {
  if (!meta.deliveryRefs) return;
  const kept = meta.deliveryRefs.filter((ref) => !(ref.state === "retryable" && ref.id === item.id
    && ref.generation === item.generation));
  if (kept.length === meta.deliveryRefs.length) return;
  meta.deliveryRefs = kept.length ? kept : null;
  if (!kept.length) meta.delivery = null;
}

export async function makeRefs(items: QueueItem[], states: RefState[]): Promise<DeliveryRef[]> {
  try {
    if (items.length !== states.length) throw new Error();
    return await Promise.all(items.map(async (item, index) => {
      const bytes = new TextEncoder().encode(item.payload);
      const hash = await crypto.subtle.digest("SHA-256", bytes);
      return { id: item.id, generation: item.generation, state: states[index],
        hash: Array.from(new Uint8Array(hash), (byte) => byte.toString(16).padStart(2, "0")).join("") };
    }));
  } catch {
    throw new Error("Queue unavailable");
  }
}

export function equalRefs(left: DeliveryRef[] | null, right: DeliveryRef[] | null): boolean {
  return left !== null && right !== null && left.length === right.length && left.every((ref, index) => {
    const other = right[index];
    return ref.id === other.id && ref.generation === other.generation && ref.hash === other.hash && ref.state === other.state;
  });
}
