import type { paths } from "../../build/contracts/ingest";
import { IngestError, ingestResponseError } from "./ingestClientError.ts";
import { untilStopped } from "./ingestRetryWait.ts";

type Operation = paths["/api/v1/ingest/batch"]["post"];
export type IngestBatch = Operation["requestBody"]["content"]["application/json"];
export type IngestResult = Operation["responses"][200]["content"]["application/json"];
export type IngestTarget = "extension-loopback";

const devicePattern = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const tokenPattern = /^[A-Za-z0-9_-]{43}$/;
const limit = 1024 * 1024;

export async function readResponse(response: Response, signal: AbortSignal): Promise<unknown> {
  if (response.status !== 200 || response.headers.get("content-type")?.split(";", 1)[0].trim().toLowerCase() !== "application/json"
    || !response.body) throw new Error();
  const reader = response.body.getReader();
  const cancel = () => { try { void reader.cancel().catch(() => undefined); } catch { /* discard stream error */ } };
  signal.addEventListener("abort", cancel, { once: true });
  if (signal.aborted) cancel();
  const chunks: Uint8Array[] = [];
  let length = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.byteLength;
      if (length > 16384) throw new Error();
      chunks.push(value);
    }
  } finally {
    signal.removeEventListener("abort", cancel);
    cancel();
  }
  const bytes = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
}

function validateResult(value: unknown, count: number): IngestResult {
  if (!value || typeof value !== "object" || Array.isArray(value)
    || Object.keys(value).sort().join(",") !== "codes,results" || !("results" in value) || !("codes" in value)
    || !Array.isArray(value.results) || !Array.isArray(value.codes)
    || value.results.length !== count || value.codes.length !== count) throw new Error();
  for (let i = 0; i < count; i++) {
    const result: unknown = value.results[i], code: unknown = value.codes[i];
    if (!((result === "accepted" || result === "duplicate") && code === null)
      && !(result === "conflict" && code === "identity_conflict")
      && !(result === "rejected" && (code === "invalid_event" || code === "not_permitted" || code === "not_committed"))) {
      throw new Error();
    }
  }
  return value as IngestResult;
}

export async function sendIngestBatch(device: string, token: string, events: IngestBatch,
                                      signal?: AbortSignal, target?: IngestTarget): Promise<IngestResult> {
  let sent = false, received = false, unsettled = false;
  let timeout: AbortSignal | undefined;
  let responseError: IngestError | undefined;
  try {
    signal?.throwIfAborted();
    if ((target !== undefined && target !== "extension-loopback")
      || !devicePattern.test(device) || !tokenPattern.test(token) || !Array.isArray(events)
      || events.length < 1 || events.length > 100 || events.some((event) => !event || event.device_id !== device)) {
      throw new Error();
    }
    const body = JSON.stringify(events);
    const count = events.length;
    if (new TextEncoder().encode(body).byteLength > limit) throw new Error();
    timeout = AbortSignal.timeout(15000);
    const active = signal ? AbortSignal.any([signal, timeout]) : timeout;
    sent = true;
    const url = target === "extension-loopback" ? "http://127.0.0.1:17890/api/v1/ingest/batch" : "/api/v1/ingest/batch";
    const pending = fetch(url, {
      method: "POST", cache: "no-store", credentials: "omit", redirect: "error",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, "X-Device-Id": device },
      body, signal: active,
    });
    let transportFailed = false;
    void pending.then(() => undefined, () => { transportFailed = true; });
    const fetched = await untilStopped(pending, active);
    if (!fetched.finished || active.aborted) {
      await Promise.resolve();
      unsettled = !transportFailed;
      void pending.then((late) => { try { void late.body?.cancel().catch(() => undefined); } catch { /* discard */ } }, () => {});
      throw new Error();
    }
    const response = fetched.value;
    received = true;
    if (response.status !== 200) {
      responseError = ingestResponseError(response);
      try { void response.body?.cancel().catch(() => undefined); } catch { /* discard error body */ }
      throw responseError;
    }
    const read = await untilStopped(readResponse(response, active), active);
    if (!read.finished || active.aborted) { unsettled = true; throw new Error(); }
    return validateResult(read.value, count);
  } catch (error) {
    if (error === responseError && responseError !== undefined) throw responseError;
    if (signal?.aborted) throw new IngestError("cancelled", sent ? "unknown" : "not_sent");
    if (!sent) throw new IngestError("invalid", "not_sent");
    if (timeout?.aborted && (unsettled || received)) throw new IngestError("action_required", "unknown");
    if (!received || timeout?.aborted) throw new IngestError("retryable", "unknown");
    throw new IngestError("protocol", "unknown", 200);
  }
}
