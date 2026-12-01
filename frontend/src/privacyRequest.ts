/** Bound privacy UI requests while retaining slots for unsettled transports. */
const pending = new Set<string>();

export async function boundedPrivacyRequest<T>(key: string, work: (signal: AbortSignal) => Promise<T>): Promise<T> {
  if (pending.has(key)) throw new Error("unavailable");
  const signal = AbortSignal.timeout(15_000);
  pending.add(key);
  const operation = Promise.resolve().then(() => {
    signal.throwIfAborted();
    return work(signal);
  });
  void operation.then(() => pending.delete(key), () => pending.delete(key));
  return new Promise<T>((resolve, reject) => {
    let finished = false;
    const finish = (action: () => void) => {
      if (finished) return;
      finished = true;
      signal.removeEventListener("abort", abort);
      action();
    };
    const abort = () => finish(() => reject(new Error("unavailable")));
    signal.addEventListener("abort", abort, { once: true });
    if (signal.aborted) abort();
    void operation.then((value) => finish(() => resolve(value)), (error: unknown) => finish(() => reject(error)));
  });
}
