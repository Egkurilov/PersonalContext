/** Positive-only confirmation; false never authorizes a resend. */
import type { paths } from "../../build/contracts/ingest";
import { readResponse } from "./ingestClient.ts";
import type { IngestBatch } from "./ingestClient.ts";
import { untilStopped } from "./ingestRetryWait.ts";

type Confirmation = paths["/api/v1/ingest/confirm"]["post"]["responses"][200]["content"]["application/json"];
const devicePattern = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const tokenPattern = /^[A-Za-z0-9_-]{43}$/;
let active = false;

export async function confirmIngestBatch(device: string, token: string, events: IngestBatch,
                                         signal: AbortSignal): Promise<Confirmation> {
  try {
    if (active || !(signal instanceof AbortSignal) || signal.aborted || !devicePattern.test(device)
      || !tokenPattern.test(token) || !Array.isArray(events) || events.length < 1 || events.length > 100
      || events.some((event) => !event || event.device_id !== device)) throw new Error();
    const body = JSON.stringify(events), count = events.length;
    if (new TextEncoder().encode(body).byteLength > 1024 * 1024) throw new Error();
    const deadline = AbortSignal.any([signal, AbortSignal.timeout(15_000)]);
    deadline.throwIfAborted();
    active = true;
    const operation = (async (): Promise<Confirmation> => {
      const response = await fetch("http://127.0.0.1:17890/api/v1/ingest/confirm", {
        method: "POST", cache: "no-store", credentials: "omit", redirect: "error",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, "X-Device-Id": device },
        body, signal: deadline,
      });
      if (deadline.aborted || response.status !== 200) {
        try { void response.body?.cancel().catch(() => undefined); } catch { /* discard */ }
        throw new Error();
      }
      const value: unknown = await readResponse(response, deadline);
      deadline.throwIfAborted();
      if (!value || typeof value !== "object" || Array.isArray(value)
        || Object.keys(value).join(",") !== "confirmed" || !("confirmed" in value)
        || !Array.isArray(value.confirmed) || value.confirmed.length !== count
        || !value.confirmed.every((item: unknown) => typeof item === "boolean")) throw new Error();
      return value as Confirmation;
    })();
    void operation.then(() => { active = false; }, () => { active = false; });
    const result = await untilStopped(operation, deadline);
    if (!result.finished || deadline.aborted) throw new Error();
    return result.value;
  } catch {
    throw new Error("Confirmation unavailable");
  }
}
