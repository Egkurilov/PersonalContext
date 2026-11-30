import { parseHttpDate } from "./ingestHttpDate.ts";

export type RetryAfter =
  | { kind: "none" }
  | { kind: "invalid" }
  | { kind: "delay"; seconds: number }
  | { kind: "date"; atMs: number };

export type IngestErrorKind = "invalid" | "cancelled" | "retryable" | "action_required" | "protocol";
export type DeliveryState = "not_sent" | "unknown";

export class IngestError extends Error {
  readonly kind: IngestErrorKind;
  readonly delivery: DeliveryState;
  readonly status: number | null;
  readonly retryAfter: RetryAfter;

  constructor(kind: IngestErrorKind, delivery: DeliveryState,
              status: number | null = null, retryAfter: RetryAfter = { kind: "none" }) {
    super("ingest unavailable");
    this.name = "IngestError";
    this.kind = kind;
    this.delivery = delivery;
    this.status = status;
    this.retryAfter = retryAfter;
  }
}

function parseRetryAfter(value: string | null): RetryAfter {
  if (value === null) return { kind: "none" };
  if (value.length > 64) return { kind: "invalid" };
  if (/^[0-9]+$/.test(value)) {
    const seconds = Number(value);
    return Number.isSafeInteger(seconds) ? { kind: "delay", seconds } : { kind: "invalid" };
  }
  const atMs = parseHttpDate(value);
  return atMs === null ? { kind: "invalid" } : { kind: "date", atMs };
}

export function ingestResponseError(response: Response): IngestError {
  const status = response.status;
  if (status === 408 || status === 429 || (status >= 500 && status <= 599)) {
    return new IngestError("retryable", "unknown", status, parseRetryAfter(response.headers.get("Retry-After")));
  }
  if (status >= 400 && status <= 499) return new IngestError("action_required", "unknown", status);
  return new IngestError("protocol", "unknown");
}

