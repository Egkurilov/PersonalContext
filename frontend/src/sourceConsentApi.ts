import { readDevices } from "./deviceAccessApi.ts";
import { boundedPrivacyRequest } from "./privacyRequest.ts";
import type { Consent } from "./consentApi";

export type Scope = "metadata" | "text" | "ocr";
export type ConsentSource = { source_id: string; device_id: string; kind: "browser" | "windows";
  paused: boolean; capability: "unverified"; revoked: boolean };
export type SourceChoice = { source: ConsentSource; scopes: Scope[] };
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const scopes = ["metadata", "text", "ocr"];

export async function readSources(): Promise<ConsentSource[]> {
  return boundedPrivacyRequest("consent-sources", async (signal) => {
    const [sourceResult, deviceResult] = await Promise.allSettled([
      fetch("/api/v1/sources?limit=500", { cache: "no-store", signal }), readDevices(signal),
    ]);
    signal.throwIfAborted();
    if (sourceResult.status !== "fulfilled" || deviceResult.status !== "fulfilled") throw new Error("unavailable");
    const response = sourceResult.value, devices = deviceResult.value;
    if (!response.ok) throw new Error("unavailable");
    const value: unknown = await response.json();
    signal.throwIfAborted();
    if (!value || typeof value !== "object" || !("sources" in value) || !Array.isArray(value.sources)
      || value.sources.length > 256 || !("next_cursor" in value) || value.next_cursor !== null) throw new Error("unavailable");
    const seen = new Set<string>();
    return value.sources.map((item: unknown) => {
      if (!item || typeof item !== "object" || !("source_id" in item) || typeof item.source_id !== "string"
        || !uuid.test(item.source_id) || seen.has(item.source_id) || !("device_id" in item)
        || typeof item.device_id !== "string" || !("kind" in item) || typeof item.kind !== "string"
        || !["browser", "windows"].includes(item.kind)
        || !("paused" in item) || typeof item.paused !== "boolean" || !("capability" in item)
        || item.capability !== "unverified") throw new Error("unavailable");
      const device = devices.find((entry) => entry.device_id === item.device_id);
      if (!device) throw new Error("unavailable");
      seen.add(item.source_id);
      return { source_id: item.source_id, device_id: item.device_id, kind: item.kind as "browser" | "windows",
        paused: item.paused, capability: "unverified" as const, revoked: device.revoked };
    });
  });
}

export async function savePausedSourceConsent(policy: Consent, source: ConsentSource, selected: Scope[]): Promise<void> {
  return savePausedSourcesConsent(policy, [{ source, scopes: selected }]);
}

export async function savePausedSourcesConsent(policy: Consent, choices: SourceChoice[]): Promise<void> {
  if (!Array.isArray(choices) || choices.length < 1 || choices.length > 64) throw new Error("unavailable");
  const seen = new Set<string>();
  for (const choice of choices) {
    const source = choice?.source, selected = choice?.scopes;
    if (!source || !uuid.test(source.source_id) || source.revoked || policy.denied.includes(source.source_id)
      || seen.has(source.source_id) || !Array.isArray(selected) || selected.length === 0
      || new Set(selected).size !== selected.length || !selected.every((scope) => scopes.includes(scope))) {
      throw new Error("unavailable");
    }
    seen.add(source.source_id);
  }
  const body = JSON.stringify({ version: policy.version, paused: true, ttl: 86400,
    allowed: choices.map(({ source }) => source.source_id), denied: policy.denied,
    grants: choices.flatMap(({ source, scopes }) => scopes.map((scope) => ({ source: source.source_id, scope }))) });
  return boundedPrivacyRequest("source-consent", async (signal) => {
    const refresh = await fetch("/api/v1/auth/csrf", { method: "POST", cache: "no-store", signal });
    if (!refresh.ok) throw new Error("unavailable");
    const value: unknown = await refresh.json();
    signal.throwIfAborted();
    if (!value || typeof value !== "object" || !("csrf" in value) || typeof value.csrf !== "string"
      || !/^[A-Za-z0-9_-]{43}$/.test(value.csrf)) throw new Error("unavailable");
    const response = await fetch("/api/v1/privacy/policy/registered", { method: "PATCH", cache: "no-store", signal,
      headers: { "Content-Type": "application/json", "X-CSRF-Token": value.csrf },
      body });
    signal.throwIfAborted();
    if (!response.ok) throw new Error("unavailable");
  });
}
