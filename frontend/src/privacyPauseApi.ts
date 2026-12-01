/** Owner-only privacy pause transport. */
import { boundedPrivacyRequest } from "./privacyRequest.ts";

export async function readPauseState(): Promise<boolean> {
  return boundedPrivacyRequest("pause-state", async (signal) => {
    const response = await fetch("/api/v1/privacy/policy", { cache: "no-store", signal });
    if (!response.ok) throw new Error("unavailable");
    const value: unknown = await response.json();
    signal.throwIfAborted();
    if (!value || typeof value !== "object" || !("effective_paused" in value)
        || typeof value.effective_paused !== "boolean") throw new Error("unavailable");
    return value.effective_paused;
  });
}

export async function pauseCapture(): Promise<void> {
  return boundedPrivacyRequest("pause", async (signal) => {
    const response = await fetch("/api/v1/auth/csrf", { method: "POST", cache: "no-store", signal });
    if (!response.ok) throw new Error("unavailable");
    const value: unknown = await response.json();
    signal.throwIfAborted();
    if (!value || typeof value !== "object" || !("csrf" in value)
        || typeof value.csrf !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(value.csrf)) throw new Error("unavailable");
    const paused = await fetch("/api/v1/privacy/pause", {
      method: "POST", headers: { "X-CSRF-Token": value.csrf }, cache: "no-store", signal,
    });
    signal.throwIfAborted();
    if (!paused.ok || paused.status !== 204) throw new Error("unavailable");
  });
}
