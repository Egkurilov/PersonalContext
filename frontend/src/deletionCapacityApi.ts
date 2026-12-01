import { boundedRetentionRequest } from "./retentionRequest.ts";

export type DeletionCapacity =
  | { state: "unconfigured"; remaining: null }
  | { state: "available"; remaining: number }
  | { state: "full"; remaining: 0 };

export async function readDeletionCapacity(): Promise<DeletionCapacity> {
  return boundedRetentionRequest("capacity", async signal => {
    const response = await fetch("/api/v1/privacy/deletion-journal/capacity", {
      cache: "no-store", credentials: "same-origin", redirect: "error", signal,
    });
    if (!response.ok) throw new Error("unavailable");
    const value: unknown = await response.json();
    if (!value || typeof value !== "object" || Array.isArray(value)
        || Object.keys(value).sort().join(",") !== "remaining,state" || !("state" in value) || !("remaining" in value)) {
      throw new Error("unavailable");
    }
    if (value.state === "unconfigured" && value.remaining === null) return { state: "unconfigured", remaining: null };
    if (value.state === "full" && value.remaining === 0) return { state: "full", remaining: 0 };
    if (value.state === "available" && typeof value.remaining === "number" && Number.isSafeInteger(value.remaining)
        && value.remaining > 0 && value.remaining <= 1_000_000) return { state: "available", remaining: value.remaining };
    throw new Error("unavailable");
  });
}
