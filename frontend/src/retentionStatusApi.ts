export type RetentionStatus = "unconfigured" | "deferred" | "scheduled";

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
