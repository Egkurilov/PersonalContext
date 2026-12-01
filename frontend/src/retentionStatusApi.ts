export type RetentionStatus = "unconfigured" | "deferred" | "scheduled";
export type JournalEligibility = "ready" | "not_fresh" | "nonempty" | "occupied";

export async function readJournalEligibility(): Promise<JournalEligibility> {
  const response = await fetch("/api/v1/privacy/deletion-journal/eligibility", {
    cache: "no-store", credentials: "same-origin", redirect: "error",
  });
  if (!response.ok) throw new Error("unavailable");
  const value: unknown = await response.json();
  if (!value || typeof value !== "object" || Array.isArray(value)
      || Object.keys(value).join(",") !== "state" || !("state" in value)) throw new Error("unavailable");
  if (value.state === "ready" || value.state === "not_fresh" || value.state === "nonempty" || value.state === "occupied") {
    return value.state;
  }
  throw new Error("unavailable");
}

export async function initializeDeletionJournal(): Promise<void> {
  const csrfResponse = await fetch("/api/v1/auth/csrf", {
    method: "POST", cache: "no-store", credentials: "same-origin", redirect: "error",
  });
  if (!csrfResponse.ok) throw new Error("unavailable");
  const value: unknown = await csrfResponse.json();
  if (!value || typeof value !== "object" || !("csrf" in value) || typeof value.csrf !== "string"
      || !/^[A-Za-z0-9_-]{43}$/.test(value.csrf)) throw new Error("unavailable");
  const response = await fetch("/api/v1/privacy/deletion-journal", {
    method: "POST", cache: "no-store", credentials: "same-origin", redirect: "error",
    headers: { "X-CSRF-Token": value.csrf },
  });
  if (!response.ok || response.status !== 204) throw new Error("unavailable");
}

export async function readRetentionStatus(): Promise<RetentionStatus> {
  const response = await fetch("/api/v1/privacy/retention/status", {
    cache: "no-store", credentials: "same-origin", redirect: "error",
  });
  if (!response.ok) throw new Error("unavailable");
  const value: unknown = await response.json();
  if (!value || typeof value !== "object" || Array.isArray(value)
      || Object.keys(value).join(",") !== "state" || !("state" in value)) throw new Error("unavailable");
  if (value.state === "unconfigured" || value.state === "deferred" || value.state === "scheduled") return value.state;
  throw new Error("unavailable");
}
