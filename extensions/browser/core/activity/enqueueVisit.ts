/** Dormant visit path. Caller attests policy, source, privacy and metadata provenance. */
import { permitted } from "../../../../frontend/src/ingestRetryWait.ts";
import { domainRules } from "../../../../frontend/src/browserSanitizer/domain.ts";
import { sanitizeWeb } from "../../../../frontend/src/browserSanitizer/web.ts";
import { enqueueObserved } from "./enqueueObserved.ts";
import { isEligible } from "./eligibility.ts";
import type { Eligibility } from "./eligibility.ts";
import type { LifecycleFence, LifecycleRevision } from "./lifecycle.ts";
import type { QueueOptions } from "../queue/storage.ts";

type Options = { signal: AbortSignal; allowed: (signal: AbortSignal) => Promise<boolean>; fence: LifecycleFence;
  revision: LifecycleRevision; limits: QueueOptions; epoch: string; clock: () => number;
  issuedAtMs: number; expiresAtMs: number; policyVersion: number; deviceId: string; sourceId: string; eventId: string;
  timezone: string; collectorVersion: string; allowedDomains: unknown; deniedDomains: unknown;
  privateState: unknown; sensitivity: unknown; observation: Eligibility };
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[47][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const whole = (value: unknown): value is number => typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
const MAX_DATE = 253_402_300_799_999;

function sourceKey(id: string): string {
  const bytes = id.replaceAll("-", "").match(/../g);
  if (!bytes || bytes.length !== 16) throw new Error();
  const encoded = btoa(String.fromCharCode(...bytes.map((value) => Number.parseInt(value, 16))))
    .replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
  return "v_" + (encoded.match(/.{1,4}/g) ?? []).join("_");
}

export async function enqueueSanitizedVisit(db: IDBDatabase, readMetadata: () => unknown, options: Options):
  Promise<{ status: "added" | "duplicate" | "conflict"; overflow: number }> {
  try {
    const { signal: ownerSignal, allowed, fence, revision, epoch, clock, issuedAtMs, expiresAtMs,
      policyVersion, deviceId, sourceId, eventId, timezone, collectorVersion, privateState, sensitivity, observation } = options;
    const limits = { maxBytes: options.limits.maxBytes, maxAgeMs: options.limits.maxAgeMs };
    const valid = fence.valid.bind(fence), rules = domainRules(options.allowedDomains, options.deniedDomains);
    if (!(ownerSignal instanceof AbortSignal) || !(revision.signal instanceof AbortSignal) || ownerSignal.aborted
      || revision.signal.aborted || typeof allowed !== "function" || typeof clock !== "function"
      || typeof readMetadata !== "function" || !valid(revision) || !isEligible(observation, fence) || observation.revision !== revision
      || !rules || privateState !== false || sensitivity !== "ordinary"
      || !uuid.test(deviceId) || !uuid.test(sourceId) || !uuid.test(eventId) || !whole(policyVersion) || policyVersion < 1
      || !whole(issuedAtMs) || !whole(expiresAtMs) || expiresAtMs <= issuedAtMs || expiresAtMs - issuedAtMs > 86_400_000
      || typeof timezone !== "string" || timezone.length < 1 || timezone.length > 128
      || typeof collectorVersion !== "string" || collectorVersion.length > 32 || !/^[0-9]+\.[0-9]+\.[0-9]+$/.test(collectorVersion)) throw new Error();
    new Intl.DateTimeFormat("en-US", { timeZone: timezone }).format(0);
    let last = clock();
    if (!whole(last) || last < issuedAtMs || last >= expiresAtMs || last > MAX_DATE) throw new Error();
    const signal = AbortSignal.any([ownerSignal, revision.signal, AbortSignal.timeout(Math.min(5_000, expiresAtMs - last))]);
    const guardedClock = (): number => {
      const current = clock();
      if (!whole(current) || current < last || current >= expiresAtMs || current > MAX_DATE || signal.aborted || !valid(revision)) throw new Error();
      last = current;
      return current;
    };
    if (!await permitted(allowed, signal) || !isEligible(observation, fence)) throw new Error();
    guardedClock();
    const metadata = readMetadata();
    const clean = sanitizeWeb(metadata, { allowedDomains: rules.allows, deniedDomains: rules.denies, private: false, sensitivity: "ordinary" });
    if (!clean || !isEligible(observation, fence)) throw new Error();
    const timestamp = new Date(guardedClock()).toISOString();
    const visit = { schema_version: 1, event_id: eventId, device_id: deviceId, source_id: sourceId,
      source_event_key: sourceKey(eventId), kind: "web_visit", started_at: timestamp, ended_at: null,
      duration_ms: null, observed_at: timestamp, timezone, granularity: "point", quality: "measured", policy_version: policyVersion,
      consent_scope: "metadata", payload: clean, provenance: { collector: "browser", collector_version: collectorVersion, import_id: null } };
    return await enqueueObserved(db, { id: eventId, payload: JSON.stringify(visit) },
      { signal, allowed, fence, revision, limits, epoch, clock: guardedClock, expiresAtMs });
  } catch { throw new Error("Visit unavailable"); }
}
