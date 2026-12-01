/** Test-only synthetic browser assertions; never queries actual browser activity. */
import { startLifecycleFence } from "../extensions/browser/core/activity/lifecycle.ts";
import { createEligibilityReader } from "../extensions/browser/core/activity/eligibility.ts";
import { enqueueSanitizedVisit } from "../extensions/browser/core/activity/enqueueVisit.ts";

export async function syntheticLiveVisit(db: IDBDatabase, epoch: string, event: any,
  limits: { maxBytes: number; maxAgeMs: number }, clock: () => number): Promise<void> {
  const listener = () => ({ addListener() {}, removeListener() {} });
  const browser = { tabs: { onActivated: listener(), onUpdated: listener(), onRemoved: listener(), onReplaced: listener(),
    query: async () => [{ id: 4, windowId: 8, active: true, incognito: false }] },
    windows: { onFocusChanged: listener(), getLastFocused: async () => ({ id: 8, focused: true, state: "normal", type: "normal" }) },
    idle: { onStateChanged: listener(), queryState: async () => "active" },
    permissions: { onRemoved: listener(), contains: async () => true }, runtime: { onSuspend: listener() } };
  const controller = new AbortController(), allowed = async () => true;
  const fence = await startLifecycleFence(browser, controller.signal, allowed);
  try {
    const observation = await createEligibilityReader(browser, fence)(controller.signal, allowed);
    const stamp = clock();
    const result = await enqueueSanitizedVisit(db, () => ({ url: event.payload.url, title: event.payload.title }), {
      signal: controller.signal, allowed, fence, revision: fence.snapshot()!, limits, epoch, observation: observation!, clock,
      issuedAtMs: stamp - 1000, expiresAtMs: stamp + 600_000, policyVersion: event.policy_version,
      deviceId: event.device_id, sourceId: event.source_id, eventId: event.event_id, timezone: "UTC", collectorVersion: "0.1.0",
      allowedDomains: ["example.org"], deniedDomains: [], privateState: false, sensitivity: "ordinary" });
    if (result.status !== "added") throw new Error("Synthetic visit unavailable");
  } finally { fence.dispose(); }
}
