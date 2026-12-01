/** Owner deletion client; the caller must display a preview before confirmation. */
import { boundedPrivacyRequest } from "./privacyRequest.ts";

export type DeleteScope = "event" | "content";
export type DeletePreview = Readonly<{ scope: DeleteScope; events: number; contents: number; jobs: number }>;
const issued = new WeakMap<DeletePreview, { id: string; confirmation: string }>();
const eventId = /^[0-9a-f]{8}-[0-9a-f]{4}-[47][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const csrfPattern = /^[A-Za-z0-9_-]{43}$/;

async function csrf(signal: AbortSignal): Promise<string> {
  const response = await fetch("/api/v1/auth/csrf", { method: "POST", cache: "no-store", credentials: "same-origin", redirect: "error", signal });
  if (!response.ok) throw new Error("unavailable");
  const value: unknown = await response.json();
  signal.throwIfAborted();
  if (!value || typeof value !== "object" || !("csrf" in value) || typeof value.csrf !== "string" || !csrfPattern.test(value.csrf)) {
    throw new Error("unavailable");
  }
  return value.csrf;
}

function parse(value: unknown, scope: DeleteScope): DeletePreview {
  if (!value || typeof value !== "object" || Array.isArray(value)
      || Object.keys(value).sort().join(",") !== "confirmation_token,contents,events,jobs,scope") throw new Error("unavailable");
  const record = value as Record<string, unknown>;
  if (record.scope !== scope || ![0, 1].includes(record.events as number) || ![0, 1].includes(record.contents as number)
      || ![0, 1].includes(record.jobs as number) || typeof record.events !== "number"
      || typeof record.contents !== "number" || typeof record.jobs !== "number"
      || (scope === "content" && (record.events !== 0 || record.jobs !== 0))
      || (scope === "event" && record.events === 0 && (record.contents !== 0 || record.jobs !== 0))) throw new Error("unavailable");
  const deletable = scope === "event" ? record.events === 1 && record.jobs === 1 : record.contents === 1;
  if (deletable ? typeof record.confirmation_token !== "string" || !csrfPattern.test(record.confirmation_token)
    : record.confirmation_token !== null) throw new Error("unavailable");
  return Object.freeze({ scope, events: record.events, contents: record.contents, jobs: record.jobs });
}

export async function previewEventDeletion(id: string, scope: DeleteScope): Promise<DeletePreview> {
  if (typeof id !== "string" || !eventId.test(id) || !["event", "content"].includes(scope)) throw new Error("unavailable");
  return boundedPrivacyRequest("event-deletion", async signal => {
    const token = await csrf(signal);
    const response = await fetch("/api/v1/privacy/deletion-preview", { method: "POST", cache: "no-store", credentials: "same-origin",
      redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": token },
      body: JSON.stringify({ event_id: id, scope }) });
    if (!response.ok || response.status !== 200) throw new Error("unavailable");
    const value: unknown = await response.json();
    signal.throwIfAborted();
    const preview = parse(value, scope);
    if (typeof (value as Record<string, unknown>).confirmation_token === "string") {
      issued.set(preview, { id, confirmation: (value as { confirmation_token: string }).confirmation_token });
    }
    return preview;
  });
}

export async function confirmEventDeletion(preview: DeletePreview, confirmed: boolean): Promise<"deleted" | "unknown"> {
  const selection = issued.get(preview);
  if (!selection || confirmed !== true || (preview.scope === "event" && (preview.events !== 1 || preview.jobs !== 1))
      || (preview.scope === "content" && preview.contents !== 1)) throw new Error("unavailable");
  issued.delete(preview);
  const { scope, events, contents, jobs } = preview;
  try {
    return await boundedPrivacyRequest("event-deletion", async signal => {
      const token = await csrf(signal);
      signal.throwIfAborted();
      const response = await fetch("/api/v1/privacy/delete-event", { method: "POST", cache: "no-store", credentials: "same-origin",
        redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": token },
        body: JSON.stringify({ event_id: selection.id, scope, counts: { events, contents, jobs }, confirm: true,
          confirmation_token: selection.confirmation }) });
      signal.throwIfAborted();
      return response.ok && response.status === 204 ? "deleted" : "unknown";
    });
  } catch { return "unknown"; }
}
