import type { IngestBatch } from "../../../../frontend/src/ingestClient.ts";
import type { QueueItem } from "./storageScan.ts";

/** Payloads must already have been authorized and sanitized before persistence. */
export function prepareBatch(items: QueueItem[], device: string): { selected: QueueItem[]; events: IngestBatch } {
  const selected: QueueItem[] = [];
  const events: unknown[] = [];
  const encoder = new TextEncoder();
  let bytes = 2;
  for (const item of items) {
    const value: unknown = JSON.parse(item.payload);
    if (!value || typeof value !== "object" || Array.isArray(value)
      || !("event_id" in value) || value.event_id !== item.id
      || !("device_id" in value) || value.device_id !== device) throw new Error();
    const size = encoder.encode(JSON.stringify(value)).byteLength + (events.length ? 1 : 0);
    if (bytes + size > 1024 * 1024) break;
    bytes += size;
    selected.push(item);
    events.push(value);
  }
  if (!selected.length) throw new Error();
  return { selected, events: events as IngestBatch };
}
