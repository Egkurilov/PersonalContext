/** Dormant snapshots only. No listener or permission request is registered. */
import { permitted, untilStopped } from "../../../../frontend/src/ingestRetryWait.ts";
import type { LifecycleFence, LifecycleRevision } from "./lifecycle.ts";

type BrowserApi = {
  permissions: { contains: (query: { permissions: string[] }) => Promise<unknown> };
  windows: { getLastFocused: () => Promise<unknown> };
  tabs: { query: (query: { active: true; windowId: number }) => Promise<unknown> };
  idle: { queryState: (seconds: number) => Promise<unknown> };
};
export type Eligibility = Readonly<{ tabId: number; windowId: number; revision: LifecycleRevision }>;
type Sample = Omit<Eligibility, "revision">;
const validId = (value: unknown): value is number => typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
const issued = new WeakSet<object>();

/** Local race guard only; the caller must supply authentic browser APIs. */
export function isEligible(value: unknown, fence: LifecycleFence): value is Eligibility {
  try {
    if (!value || typeof value !== "object" || !issued.has(value)) return false;
    const snapshot = value as Eligibility;
    return !snapshot.revision.signal.aborted && fence.valid(snapshot.revision);
  } catch { return false; }
}

/** Caller must supply the actual trusted APIs, current authorization and revocation-linked cancellation. */
export function createEligibilityReader(browser: BrowserApi, fence: LifecycleFence | null): (signal: AbortSignal,
  allowed: (signal: AbortSignal) => Promise<boolean>) => Promise<Eligibility | null> {
  let active = false;
  return async (signal, allowed) => {
    if (active || !(signal instanceof AbortSignal) || signal.aborted || typeof allowed !== "function") return null;
    let revision: LifecycleRevision | null;
    try { revision = fence?.snapshot() ?? null; if (!revision || !fence?.valid(revision)) return null; } catch { return null; }
    let deadline: AbortSignal;
    try { deadline = AbortSignal.any([signal, AbortSignal.timeout(5_000)]); } catch { return null; }
    active = true;
    const work = (async (): Promise<Eligibility | null> => {
      try {
        const check = async (): Promise<void> => {
          if (!fence?.valid(revision) || !await permitted(allowed, deadline) || deadline.aborted || !fence.valid(revision)
            || await browser.permissions.contains({ permissions: ["idle"] }) !== true || deadline.aborted || !fence.valid(revision)) throw new Error();
        };
        const sample = async (): Promise<Sample> => {
          await check();
          if (await browser.idle.queryState(60) !== "active" || deadline.aborted) throw new Error();
          await check();
          const value = await browser.windows.getLastFocused();
          if (deadline.aborted || !value || typeof value !== "object") throw new Error();
          const window = value as Record<string, unknown>;
          if (!validId(window.id) || window.focused !== true || window.type !== "normal"
            || !(window.state === "normal" || window.state === "maximized" || window.state === "fullscreen")) throw new Error();
          await check();
          if (await browser.idle.queryState(60) !== "active" || deadline.aborted) throw new Error();
          await check();
          const tabs = await browser.tabs.query({ active: true, windowId: window.id });
          if (deadline.aborted || !Array.isArray(tabs) || tabs.length !== 1 || !tabs[0] || typeof tabs[0] !== "object") throw new Error();
          const tab = tabs[0] as Record<string, unknown>;
          if (!validId(tab.id) || tab.windowId !== window.id || tab.active !== true || tab.incognito !== false) throw new Error();
          return { tabId: tab.id, windowId: window.id };
        };
        const first = await sample(), second = await sample();
        await check();
        return first.tabId === second.tabId && first.windowId === second.windowId && revision
          ? { ...second, revision } : null;
      } catch { return null; }
    })();
    void work.then(() => { active = false; }, () => { active = false; });
    try {
      const result = await untilStopped(work, deadline);
      if (!result.finished || deadline.aborted || !fence?.valid(revision) || !result.value) return null;
      const snapshot = Object.freeze(result.value);
      issued.add(snapshot);
      return snapshot;
    } catch { return null; }
  };
}
