import { boundedRetentionRequest } from "./retentionRequest.ts";

export type ClockStatus = "clock_error" | "restart_required" | "unavailable";

export async function readRetentionClockStatus(): Promise<ClockStatus> {
  return boundedRetentionRequest("clock-status", async signal => {
    const response = await fetch("/api/v1/privacy/retention/clock/status", {
      cache: "no-store", credentials: "same-origin", redirect: "error", signal,
    });
    if (!response.ok) throw new Error("unavailable");
    const value: unknown = await response.json();
    if (!value || typeof value !== "object" || Array.isArray(value)
        || Object.keys(value).join(",") !== "state" || !("state" in value)) throw new Error("unavailable");
    if (value.state === "clock_error" || value.state === "restart_required" || value.state === "unavailable") {
      return value.state;
    }
    throw new Error("unavailable");
  });
}

export async function recoverRetentionClock(): Promise<void> {
  return boundedRetentionRequest("clock-recover", async signal => {
    const csrf = await fetch("/api/v1/auth/csrf", {
      method: "POST", cache: "no-store", credentials: "same-origin", redirect: "error", signal,
    });
    if (!csrf.ok) throw new Error("unavailable");
    const value: unknown = await csrf.json();
    if (!value || typeof value !== "object" || !("csrf" in value) || typeof value.csrf !== "string"
        || !/^[A-Za-z0-9_-]{43}$/.test(value.csrf)) throw new Error("unavailable");
    signal.throwIfAborted();
    const response = await fetch("/api/v1/privacy/retention/clock/recover", {
      method: "POST", cache: "no-store", credentials: "same-origin", redirect: "error", signal,
      headers: { "X-CSRF-Token": value.csrf, "X-PC-Confirmation": "verified-system-time" },
    });
    if (!response.ok || response.status !== 204) throw new Error("unavailable");
  });
}
