import { IngestError } from "./ingestClientError.ts";

// null means the caller must retain the batch and stop this retry cycle.
export function retryDelay(error: IngestError, failures: number, remainingMs: number,
                           wallMs: number, random: number): number | null {
  if (error.kind !== "retryable" || !Number.isInteger(failures) || failures < 1 || failures > 5
    || !Number.isFinite(remainingMs) || remainingMs <= 0 || !Number.isFinite(wallMs)
    || !Number.isFinite(random) || random < 0 || random >= 1) return null;
  const window = Math.min(30000, 1000 * 2 ** (failures - 1));
  let minimum = 0;
  const hint = error.retryAfter;
  if (hint.kind === "invalid") return null;
  if (hint.kind === "delay") {
    if (!Number.isSafeInteger(hint.seconds) || hint.seconds < 0 || hint.seconds > remainingMs / 1000) return null;
    minimum = hint.seconds * 1000;
  }
  if (hint.kind === "date") {
    if (!Number.isSafeInteger(hint.atMs)) return null;
    minimum = Math.max(0, hint.atMs - wallMs);
  }
  const delay = Math.ceil(Math.max(minimum, window / 2 + random * window / 2));
  return Number.isSafeInteger(delay) && delay < remainingMs ? delay : null;
}
