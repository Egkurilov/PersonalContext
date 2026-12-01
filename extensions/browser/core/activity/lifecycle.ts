/** Dormant lifecycle fence. Starting it never observes or retains event payloads. */
import { permitted, untilStopped } from "../../../../frontend/src/ingestRetryWait.ts";

type Event = { addListener: (listener: () => void) => void; removeListener: (listener: () => void) => void };
type BrowserEvents = {
  tabs: { onActivated: Event; onUpdated: Event; onRemoved: Event; onReplaced: Event };
  windows: { onFocusChanged: Event }; idle: { onStateChanged: Event };
  permissions: { onRemoved: Event; contains: (query: { permissions: string[] }) => Promise<unknown> };
  runtime: { onSuspend: Event };
};
export type LifecycleRevision = Readonly<{ signal: AbortSignal }>;
export type LifecycleFence = { snapshot: () => LifecycleRevision | null; valid: (token: LifecycleRevision | null) => boolean; dispose: () => void };
const starting = new WeakSet<object>(), active = new WeakSet<object>();

/** Caller must provide trusted browser events and revocation-linked cancellation. */
export async function startLifecycleFence(browser: BrowserEvents, signal: AbortSignal,
  allowed: (signal: AbortSignal) => Promise<boolean>): Promise<LifecycleFence | null> {
  if (!browser || typeof browser !== "object" || starting.has(browser) || active.has(browser)
    || !(signal instanceof AbortSignal) || signal.aborted || typeof allowed !== "function") return null;
  let deadline: AbortSignal;
  try { deadline = AbortSignal.any([signal, AbortSignal.timeout(5_000)]); } catch { return null; }
  starting.add(browser);
  let controller = new AbortController(), live = true;
  let token: LifecycleRevision | null = Object.freeze({ signal: controller.signal });
  const registered: Event[] = [];
  const invalidate = (): void => {
    if (!live) return;
    const previous = controller;
    controller = new AbortController();
    token = Object.freeze({ signal: controller.signal });
    previous.abort();
  };
  const dispose = (): void => {
    if (!live) return;
    live = false;
    token = null;
    controller.abort();
    signal.removeEventListener("abort", dispose);
    deadline.removeEventListener("abort", dispose);
    let failed = false;
    for (const event of registered.reverse()) {
      try { event.removeListener(invalidate); } catch { failed = true; }
    }
    if (failed) active.add(browser); else active.delete(browser);
  };
  signal.addEventListener("abort", dispose, { once: true });
  deadline.addEventListener("abort", dispose, { once: true });
  const work = (async (): Promise<LifecycleFence | null> => {
    try {
      const check = async (): Promise<void> => {
        if (!live || deadline.aborted || !await permitted(allowed, deadline) || !live || deadline.aborted
          || await browser.permissions.contains({ permissions: ["idle"] }) !== true || !live || deadline.aborted) throw new Error();
      };
      await check();
      const events = [browser.tabs.onActivated, browser.tabs.onUpdated, browser.tabs.onRemoved, browser.tabs.onReplaced,
        browser.windows.onFocusChanged, browser.idle.onStateChanged, browser.permissions.onRemoved, browser.runtime.onSuspend];
      for (const event of events) {
        if (!live || deadline.aborted || !event || typeof event.addListener !== "function" || typeof event.removeListener !== "function") throw new Error();
        registered.push(event);
        event.addListener(invalidate);
      }
      await check();
      if (!live || deadline.aborted || signal.aborted) throw new Error();
      active.add(browser);
      deadline.removeEventListener("abort", dispose);
      return { snapshot: () => live && !signal.aborted ? token : null,
        valid: (value) => live && !signal.aborted && value !== null && value === token, dispose };
    } catch { dispose(); return null; }
  })();
  void work.then(() => starting.delete(browser), () => starting.delete(browser));
  try {
    const result = await untilStopped(work, deadline);
    if (result.finished && !deadline.aborted) return result.value;
    dispose();
  } catch { dispose(); }
  return null;
}
