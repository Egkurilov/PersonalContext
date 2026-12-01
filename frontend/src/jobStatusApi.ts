export type JobStatus = {
  scope: "unexpired_event_normalization";
  pending: number;
  running: number;
  done: number;
  failed: number;
  handler_registered: boolean;
};

export async function readJobStatus(signal?: AbortSignal): Promise<JobStatus> {
  const response = await fetch("/api/v1/jobs/status", {
    cache: "no-store", credentials: "same-origin", redirect: "error", signal,
  });
  if (!response.ok) throw new Error("unavailable");
  const value: unknown = await response.json();
  if (!value || typeof value !== "object" || Array.isArray(value)
      || Object.keys(value).sort().join(",") !== "done,failed,handler_registered,pending,running,scope") throw new Error("unavailable");
  const row = value as Record<string, unknown>;
  if (row.scope !== "unexpired_event_normalization" || typeof row.handler_registered !== "boolean"
      || ![row.pending, row.running, row.done, row.failed].every(
        (count) => typeof count === "number" && Number.isSafeInteger(count) && count >= 0)) {
    throw new Error("unavailable");
  }
  return { scope: row.scope, pending: row.pending as number, running: row.running as number,
    done: row.done as number, failed: row.failed as number, handler_registered: row.handler_registered };
}
