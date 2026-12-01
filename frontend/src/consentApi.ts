/** Owner policy transport: withdrawal never grants or resumes capture. */
import { boundedPrivacyRequest } from "./privacyRequest.ts";

export type Consent = {
  version: number; effective_paused: boolean; expires_at: number;
  allowed: string[]; denied: string[]; grants: { source: string; scope: string }[];
};

export async function readConsent(): Promise<Consent> {
  return boundedPrivacyRequest("consent-state", async (signal) => {
    const response = await fetch("/api/v1/privacy/policy", { cache: "no-store", signal });
    if (!response.ok) throw new Error("unavailable");
    const value: unknown = await response.json();
    signal.throwIfAborted();
    if (!value || typeof value !== "object") throw new Error("unavailable");
    const p = value as Record<string, unknown>;
    const strings = (v: unknown): v is string[] => Array.isArray(v) && v.every((s) => typeof s === "string");
    if (!Number.isSafeInteger(p.version) || (p.version as number) < 1 || typeof p.effective_paused !== "boolean"
      || !Number.isSafeInteger(p.expires_at) || (p.expires_at as number) < 0
      || !strings(p.allowed) || !strings(p.denied) || !Array.isArray(p.grants)
      || !p.grants.every((g: unknown) => !!g && typeof g === "object" && "source" in g && typeof g.source === "string"
        && "scope" in g && typeof g.scope === "string" && ["metadata", "text", "ocr"].includes(g.scope))) {
      throw new Error("unavailable");
    }
    return { version: p.version as number, effective_paused: p.effective_paused, expires_at: p.expires_at as number,
      allowed: p.allowed, denied: p.denied, grants: p.grants };
  });
}

export async function withdrawConsent(policy: Consent): Promise<void> {
  const body = JSON.stringify({ version: policy.version, paused: true, ttl: 1,
    allowed: [], denied: policy.denied, grants: [] });
  return boundedPrivacyRequest("withdraw", async (signal) => {
    const csrfResponse = await fetch("/api/v1/auth/csrf", { method: "POST", cache: "no-store", signal });
    if (!csrfResponse.ok) throw new Error("unavailable");
    const value: unknown = await csrfResponse.json();
    signal.throwIfAborted();
    if (!value || typeof value !== "object" || !("csrf" in value) || typeof value.csrf !== "string"
      || !/^[A-Za-z0-9_-]{43}$/.test(value.csrf)) throw new Error("unavailable");
    const response = await fetch("/api/v1/privacy/policy", { method: "PATCH", cache: "no-store", signal,
      headers: { "Content-Type": "application/json", "X-CSRF-Token": value.csrf },
      body });
    signal.throwIfAborted();
    if (!response.ok) throw new Error("unavailable");
  });
}
