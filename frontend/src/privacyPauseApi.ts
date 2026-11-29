/** Owner-only privacy pause transport. */
export async function readPauseState(): Promise<boolean> {
  const response = await fetch("/api/v1/privacy/policy", { cache: "no-store" });
  if (!response.ok) throw new Error("unavailable");
  const value: unknown = await response.json();
  if (!value || typeof value !== "object" || !("effective_paused" in value)
      || typeof value.effective_paused !== "boolean") throw new Error("unavailable");
  return value.effective_paused;
}

export async function pauseCapture(): Promise<void> {
  const response = await fetch("/api/v1/auth/csrf", { method: "POST", cache: "no-store" });
  if (!response.ok) throw new Error("unavailable");
  const value: unknown = await response.json();
  if (!value || typeof value !== "object" || !("csrf" in value)
      || typeof value.csrf !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(value.csrf)) throw new Error("unavailable");
  const paused = await fetch("/api/v1/privacy/pause", {
    method: "POST", headers: { "X-CSRF-Token": value.csrf }, cache: "no-store",
  });
  if (!paused.ok || paused.status !== 204) throw new Error("unavailable");
}
