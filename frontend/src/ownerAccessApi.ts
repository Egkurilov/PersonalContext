/** Bounded owner-session transport; errors never contain request data. */
import { boundedPrivacyRequest } from "./privacyRequest.ts";

type State = "in" | "out";
type Login = "accepted" | "invalid" | "limited";
const options = { cache: "no-store", credentials: "same-origin", redirect: "error" } as const;

async function safe<T>(key: string, operation: (signal: AbortSignal) => Promise<T>): Promise<T> {
  try { return await boundedPrivacyRequest(key, operation); }
  catch { throw new Error("unavailable"); }
}

export async function readOwnerState(): Promise<State> {
  return safe("owner-status", async signal => {
    const response = await fetch("/api/v1/auth/me", { ...options, signal });
    signal.throwIfAborted();
    if (response.status === 401) return "out";
    if (!response.ok || response.status !== 200) throw new Error("unavailable");
    const value: unknown = await response.json();
    signal.throwIfAborted();
    if (!value || typeof value !== "object" || Array.isArray(value) || Object.keys(value).join() !== "role"
        || !("role" in value) || value.role !== "owner") throw new Error("unavailable");
    return "in";
  });
}

export async function loginOwner(password: string): Promise<Login> {
  return safe("owner-auth-change", async signal => {
    const response = await fetch("/api/v1/auth/login", { ...options, signal, method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password }) });
    signal.throwIfAborted();
    if (response.status === 401) return "invalid";
    if (response.status === 429) return "limited";
    if (!response.ok || response.status !== 200) throw new Error("unavailable");
    return "accepted";
  });
}

export async function logoutOwner(): Promise<"out"> {
  return safe<"out">("owner-auth-change", async signal => {
    const response = await fetch("/api/v1/auth/csrf", { ...options, signal, method: "POST" });
    signal.throwIfAborted();
    if (response.status === 401) return "out";
    if (!response.ok || response.status !== 200) throw new Error("unavailable");
    const value: unknown = await response.json();
    signal.throwIfAborted();
    if (!value || typeof value !== "object" || !("csrf" in value) || typeof value.csrf !== "string"
        || !/^[A-Za-z0-9_-]{43}$/.test(value.csrf)) throw new Error("unavailable");
    const result = await fetch("/api/v1/auth/logout", { ...options, signal, method: "POST", headers: { "X-CSRF-Token": value.csrf } });
    signal.throwIfAborted();
    if (!result.ok || result.status !== 204) throw new Error("unavailable");
    return "out";
  });
}
