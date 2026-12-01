import { sendIngestBatch } from "./ingestClient.ts";
import type { IngestBatch, IngestResult, IngestTarget } from "./ingestClient.ts";
import { IngestError } from "./ingestClientError.ts";
import { retryDelay } from "./ingestRetryDelay.ts";
import { permitted, untilStopped, waitFor } from "./ingestRetryWait.ts";

export type IngestRetryOptions = {
  signal: AbortSignal;
  allowed: (signal: AbortSignal) => Promise<boolean>;
  maxAttempts?: number;
  maxElapsedMs?: number;
  target?: IngestTarget;
};

// The caller must sanitize and attest the whole batch and link signal to pause/revocation.
export async function sendIngestBatchWithRetry(device: string, token: string, events: IngestBatch,
                                               options: IngestRetryOptions): Promise<IngestResult> {
  let attempted = false;
  const outcome = () => attempted ? "unknown" : "not_sent";
  let userSignal: AbortSignal, allowed: IngestRetryOptions["allowed"], attempts: number, budget: number, target: IngestTarget | undefined;
  try {
    userSignal = options.signal;
    allowed = options.allowed;
    attempts = options.maxAttempts ?? 5;
    budget = options.maxElapsedMs ?? 120000;
    target = options.target;
    if (!(userSignal instanceof AbortSignal) || typeof allowed !== "function" || !Number.isInteger(attempts)
      || attempts < 1 || attempts > 5 || !Number.isInteger(budget) || budget < 1000 || budget > 120000
      || (target !== undefined && target !== "extension-loopback")) throw new Error();
  } catch {
    throw new IngestError("invalid", "not_sent");
  }
  let deadline: AbortSignal, signal: AbortSignal, startMono: number, startWall: number;
  try {
    deadline = AbortSignal.timeout(budget);
    signal = AbortSignal.any([userSignal, deadline]);
    startMono = performance.now();
    startWall = Date.now();
  } catch {
    throw new IngestError("invalid", "not_sent");
  }
  const interrupted = () => new IngestError(userSignal.aborted ? "cancelled" : "retryable", outcome());
  let highMono = startMono;
  function clock(): { remaining: number; wall: number } | null {
    try {
      const mono = performance.now(), wall = Date.now(), expectedWall = startWall + mono - startMono;
      if (![startMono, startWall, mono, wall, expectedWall].every(Number.isFinite) || mono < highMono
        || Math.abs(wall - expectedWall) > 2000) return null;
      highMono = mono;
      return { remaining: budget - (mono - startMono), wall: Math.min(wall, expectedWall) };
    } catch { return null; }
  }
  if (signal.aborted) throw interrupted();
  if (!clock()) throw new IngestError("action_required", outcome());
  if (!await permitted(allowed, signal)) {
    throw signal.aborted ? interrupted() : new IngestError("action_required", outcome());
  }
  if (signal.aborted) throw interrupted();
  const ready = clock();
  if (!ready) throw new IngestError("action_required", outcome());
  if (ready.remaining <= 0) throw interrupted();
  let snapshot: IngestBatch;
  try {
    if (!Array.isArray(events) || events.length < 1 || events.length > 100) throw new Error();
    const body = JSON.stringify(events);
    if (new TextEncoder().encode(body).byteLength > 1024 * 1024) throw new Error();
    snapshot = JSON.parse(body) as IngestBatch;
  } catch {
    throw new IngestError("invalid", "not_sent");
  }
  let last: IngestError | null = null;
  for (let attempt = 1; attempt <= attempts; attempt++) {
    if (signal.aborted) throw interrupted();
    if (!await permitted(allowed, signal)) {
      throw signal.aborted ? interrupted() : new IngestError("action_required", outcome());
    }
    if (signal.aborted) throw interrupted();
    const before = clock();
    if (!before) throw new IngestError("action_required", outcome());
    if (before.remaining <= 0) throw last ?? interrupted();
    try {
      attempted = true;
      const result = await untilStopped(sendIngestBatch(device, token, snapshot, signal, target), signal);
      if (!result.finished) throw interrupted();
      return result.value;
    } catch (error) {
      if (userSignal.aborted) throw interrupted();
      if (!(error instanceof IngestError)) throw new IngestError("protocol", outcome());
      last = error;
      if (error.kind !== "retryable" && error.kind !== "cancelled") throw error;
      if (deadline.aborted) throw interrupted();
      if (error.kind !== "retryable" || attempt === attempts) throw error;
      const after = clock();
      if (!after) throw new IngestError("action_required", outcome());
      let delay: number | null;
      try { delay = retryDelay(error, attempt, after.remaining, after.wall, Math.random()); }
      catch { throw new IngestError("action_required", outcome()); }
      if (delay === null) throw error;
      let waited = false;
      try { waited = await waitFor(delay, signal); }
      catch { throw new IngestError("action_required", outcome()); }
      if (!waited) {
        throw signal.aborted ? interrupted() : new IngestError("action_required", outcome());
      }
    }
  }
  throw last ?? new IngestError("protocol", outcome());
}
