export async function permitted(check: (signal: AbortSignal) => Promise<boolean>, signal: AbortSignal): Promise<boolean> {
  if (signal.aborted) return false;
  let onAbort = () => {};
  const cancelled = new Promise<boolean>((resolve) => {
    onAbort = () => resolve(false);
    signal.addEventListener("abort", onAbort, { once: true });
    if (signal.aborted) onAbort();
  });
  try {
    const result = Promise.resolve().then(() => signal.aborted ? false : check(signal)).then((value) => value === true, () => false);
    return await Promise.race([result, cancelled]);
  } finally {
    signal.removeEventListener("abort", onAbort);
  }
}

export async function untilStopped<T>(work: Promise<T>, signal: AbortSignal): Promise<{ finished: true; value: T } | { finished: false }> {
  const settled = work.then((value) => ({ finished: true as const, value }));
  if (signal.aborted) {
    void settled.catch(() => undefined);
    return { finished: false };
  }
  let onAbort = () => {};
  const cancelled = new Promise<{ finished: false }>((resolve) => {
    onAbort = () => resolve({ finished: false });
    signal.addEventListener("abort", onAbort, { once: true });
    if (signal.aborted) onAbort();
  });
  try {
    return await Promise.race([settled, cancelled]);
  } finally {
    signal.removeEventListener("abort", onAbort);
  }
}

export async function waitFor(delayMs: number, signal: AbortSignal): Promise<boolean> {
  let previous = performance.now();
  if (!Number.isFinite(previous) || !Number.isSafeInteger(delayMs) || delayMs < 0) return false;
  const target = previous + delayMs;
  while (!signal.aborted) {
    const now = performance.now();
    if (!Number.isFinite(now) || now < previous) return false;
    if (now >= target) return true;
    previous = now;
    const elapsed = await new Promise<boolean>((resolve) => {
      const onAbort = () => { clearTimeout(timer); signal.removeEventListener("abort", onAbort); resolve(false); };
      const timer = setTimeout(() => { signal.removeEventListener("abort", onAbort); resolve(true); }, Math.ceil(target - now));
      signal.addEventListener("abort", onAbort, { once: true });
      if (signal.aborted) onAbort();
    });
    if (!elapsed) return false;
  }
  return false;
}
