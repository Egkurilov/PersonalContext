import { readDevices } from "./deviceAccessApi.ts";
import type { Consent } from "./consentApi";

export type Scope = "metadata" | "text" | "ocr";
export type ConsentSource = { source_id: string; device_id: string; kind: "browser" | "windows";
  paused: boolean; capability: "unverified"; revoked: boolean };
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const scopes = ["metadata", "text", "ocr"];

export async function readSources(): Promise<ConsentSource[]> {
  const [response, devices] = await Promise.all([
    fetch("/api/v1/sources?limit=500", { cache: "no-store" }), readDevices(),
  ]);
  if (!response.ok) throw new Error("unavailable");
  const value: unknown = await response.json();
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
}

export async function savePausedSourceConsent(policy: Consent, source: ConsentSource, selected: Scope[]): Promise<void> {
  if (!source || !uuid.test(source.source_id) || source.revoked || policy.denied.includes(source.source_id)
    || selected.length === 0 || new Set(selected).size !== selected.length
    || !selected.every((scope) => scopes.includes(scope))) throw new Error("unavailable");
  const refresh = await fetch("/api/v1/auth/csrf", { method: "POST", cache: "no-store" });
  if (!refresh.ok) throw new Error("unavailable");
  const value: unknown = await refresh.json();
  if (!value || typeof value !== "object" || !("csrf" in value) || typeof value.csrf !== "string"
    || !/^[A-Za-z0-9_-]{43}$/.test(value.csrf)) throw new Error("unavailable");
  const response = await fetch("/api/v1/privacy/policy", { method: "PATCH", cache: "no-store",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": value.csrf },
    body: JSON.stringify({ version: policy.version, paused: true, ttl: 86400, allowed: [source.source_id],
      denied: policy.denied, grants: selected.map((scope) => ({ source: source.source_id, scope })) }) });
  if (!response.ok) throw new Error("unavailable");
}
