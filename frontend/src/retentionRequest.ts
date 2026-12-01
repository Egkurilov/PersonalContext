import { untilStopped } from "./ingestRetryWait.ts";

const pending = new Set<string>();

// Retain the slot until the underlying operation actually settles, even when
// a broken transport ignores cancellation. This prevents unbounded overlap.
export async function boundedRetentionRequest<T>(key: string, work: (signal: AbortSignal) => Promise<T>): Promise<T> {
  if (pending.has(key)) throw new Error("unavailable");
  const signal = AbortSignal.timeout(15_000);
  pending.add(key);
  const operation = Promise.resolve().then(() => {
    signal.throwIfAborted();
    return work(signal);
  });
  void operation.then(() => pending.delete(key), () => pending.delete(key));
  const result = await untilStopped(operation, signal);
  if (!result.finished || signal.aborted) throw new Error("unavailable");
  return result.value;
}
