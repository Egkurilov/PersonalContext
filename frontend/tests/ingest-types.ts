import type { components, paths } from "../../build/contracts/ingest";
import type { IngestError, RetryAfter } from "../src/ingestClientError";
import type { IngestRetryOptions } from "../src/ingestRetry";

type Operation = paths["/api/v1/ingest/batch"]["post"];
type Batch = Operation["requestBody"]["content"]["application/json"];
type Result = Operation["responses"][200]["content"]["application/json"];
type Confirmation = paths["/api/v1/ingest/confirm"]["post"]["responses"][200]["content"]["application/json"];
type Visit = components["schemas"]["WebVisit"];

const event: Visit = {
  schema_version: 1,
  event_id: "00000000-0000-4000-8000-000000000001",
  device_id: "00000000-0000-4000-8000-000000000002",
  source_id: "00000000-0000-4000-8000-000000000003",
  source_event_key: "synthetic",
  kind: "web_visit",
  quality: "measured",
  timezone: "UTC",
  policy_version: 1,
  consent_scope: "metadata",
  granularity: "point",
  duration_ms: null,
  started_at: "2026-01-01T00:00:00Z",
  ended_at: null,
  observed_at: "2026-01-01T00:00:00Z",
  provenance: { collector: "browser", collector_version: "1.0.0", import_id: null },
  payload: { domain: "example.org", url: "https://example.org/" },
};
const media: components["schemas"]["MediaPlay"] = { ...event, kind: "media_play", granularity: "interval", quality: "measured",
  duration_ms: 1000, ended_at: "2026-01-01T00:00:01Z", observed_at: "2026-01-01T00:00:01Z",
  payload: { ...event.payload, foreground: true, media_id: null, author: null } };
const batch: Batch = [event, media];
const result: Result = { results: ["accepted", "duplicate", "conflict", "rejected"],
  codes: [null, null, "identity_conflict", "not_permitted"] };
const confirmation: Confirmation = { confirmed: [true, false] };
// @ts-expect-error confirmation values are strictly boolean
const badConfirmation: Confirmation = { confirmed: ["unknown"] };
const header: Operation["parameters"]["header"] = { "X-Device-Id": event.device_id };
const retryHint: RetryAfter = { kind: "delay", seconds: 1 };
const errorKind: IngestError["kind"] = "retryable";
const retryOptions: IngestRetryOptions = { signal: new AbortController().signal, allowed: async () => true };
// @ts-expect-error a caller must provide a policy check
const uncheckedRetry: IngestRetryOptions = { signal: new AbortController().signal };
// @ts-expect-error a retry hint cannot contain untrusted server text
const unsafeHint: RetryAfter = { kind: "delay", seconds: "synthetic" };
// @ts-expect-error unknown result is not part of the wire contract
const badResult: Result = { results: ["accepted_by_guess"], codes: [null] };
// @ts-expect-error response codes are bounded and contain no payloads
const badCode: Result = { results: ["rejected"], codes: ["unknown_code"] };
// @ts-expect-error unsupported kind is not an implemented event
const badEvent: Batch = [{ ...event, kind: "unknown" }];
// @ts-expect-error device binding is required
const badHeader: Operation["parameters"]["header"] = {};
void [batch, result, confirmation, badConfirmation, header, retryHint, errorKind, retryOptions, uncheckedRetry, unsafeHint, badResult, badCode, badEvent, badHeader];
