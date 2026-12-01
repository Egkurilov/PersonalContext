import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { confirmEventDeletion, previewEventDeletion } from "../src/eventDeleteApi.ts";

const id = "11111111-1111-4111-8111-111111111111", csrf = "s".repeat(43);
const counts = { scope: "event", events: 1, contents: 0, jobs: 1 };
const confirmation = "c".repeat(43), offered = { ...counts, confirmation_token: confirmation };
afterEach(() => mock.restoreAll());
test("preview and confirmed deletion send a frozen, locally issued snapshot once", async () => {
  const calls = [];
  mock.method(globalThis, "fetch", async (url, options) => {
    calls.push({ url, options });
    if (url.endsWith("/csrf")) return { ok: true, json: async () => ({ csrf }) };
    if (url.endsWith("/deletion-preview")) return { ok: true, status: 200, json: async () => ({ ...offered }) };
    return { ok: true, status: 204 };
  });
  const preview = await previewEventDeletion(id, "event");
  assert.ok(Object.isFrozen(preview));
  assert.equal(await confirmEventDeletion(preview, true), "deleted");
  assert.deepEqual(calls.map(x => x.url), ["/api/v1/auth/csrf", "/api/v1/privacy/deletion-preview",
    "/api/v1/auth/csrf", "/api/v1/privacy/delete-event"]);
  assert.deepEqual(JSON.parse(calls[3].options.body), { event_id: id, scope: "event",
    counts: { events: 1, contents: 0, jobs: 1 }, confirm: true, confirmation_token: confirmation });
  assert.equal(calls[3].options.headers["X-CSRF-Token"], csrf);
  assert.equal(calls[3].options.cache, "no-store");
  await assert.rejects(confirmEventDeletion(preview, true));
  assert.equal(calls.length, 4);
});

test("unissued, absent, malformed and unconfirmed selections cannot delete", async () => {
  let response = { ...counts, events: 0, jobs: 0, confirmation_token: null };
  const fetch = mock.method(globalThis, "fetch", async (url) => url.endsWith("/csrf")
    ? { ok: true, json: async () => ({ csrf }) } : { ok: true, status: 200, json: async () => response });
  await assert.rejects(previewEventDeletion("invalid", "event"));
  assert.equal(fetch.mock.callCount(), 0);
  await assert.rejects(confirmEventDeletion({ ...counts }, true));
  const empty = await previewEventDeletion(id, "event");
  await assert.rejects(confirmEventDeletion(empty, true));
  response = { ...offered, unexpected: "synthetic" };
  await assert.rejects(previewEventDeletion(id, "event"));
  response = { ...offered, contents: true };
  await assert.rejects(previewEventDeletion(id, "event"));
  response = { ...offered, confirmation_token: "invalid" };
  await assert.rejects(previewEventDeletion(id, "event"));
  response = { ...offered, confirmation_token: null };
  await assert.rejects(previewEventDeletion(id, "event"));
  response = offered;
  const valid = await previewEventDeletion(id, "event");
  await assert.rejects(confirmEventDeletion(valid, false));
  assert.equal(fetch.mock.calls.filter(call => call.arguments[0].endsWith("/delete-event")).length, 0);
});

test("a lost response remains unknown and cannot replay the same preview", async () => {
  const delayed = Promise.withResolvers(), stopped = new AbortController();
  mock.method(AbortSignal, "timeout", () => stopped.signal);
  const fetch = mock.method(globalThis, "fetch", async (url) => {
    if (url.endsWith("/csrf")) return { ok: true, json: async () => ({ csrf }) };
    if (url.endsWith("/deletion-preview")) return { ok: true, status: 200, json: async () => offered };
    return delayed.promise;
  });
  const preview = await previewEventDeletion(id, "event"), running = confirmEventDeletion(preview, true);
  await new Promise(resolve => setImmediate(resolve));
  stopped.abort();
  assert.equal(await running, "unknown");
  await assert.rejects(confirmEventDeletion(preview, true));
  assert.equal(fetch.mock.calls.filter(call => call.arguments[0].endsWith("/delete-event")).length, 1);
  delayed.resolve({ ok: true, status: 204 });
  await new Promise(resolve => setImmediate(resolve));
});

test("late CSRF after timeout never dispatches deletion", async () => {
  const delayed = Promise.withResolvers(), stopped = new AbortController();
  mock.method(AbortSignal, "timeout", () => stopped.signal);
  let calls = 0;
  mock.method(globalThis, "fetch", async url => {
    calls++;
    if (calls === 1) return { ok: true, json: async () => ({ csrf }) };
    if (url.endsWith("/deletion-preview")) return { ok: true, status: 200, json: async () => offered };
    return delayed.promise;
  });
  const preview = await previewEventDeletion(id, "event"), running = confirmEventDeletion(preview, true);
  await new Promise(resolve => setImmediate(resolve));
  stopped.abort();
  assert.equal(await running, "unknown");
  delayed.resolve({ ok: true, json: async () => ({ csrf }) });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(calls, 3);
});

test("content-only preview submits its exact scope and preserves the event", async () => {
  let payload;
  mock.method(globalThis, "fetch", async (url, options) => {
    if (url.endsWith("/csrf")) return { ok: true, json: async () => ({ csrf }) };
    if (url.endsWith("/deletion-preview")) return { ok: true, status: 200,
      json: async () => ({ scope: "content", events: 0, contents: 1, jobs: 0, confirmation_token: confirmation }) };
    payload = JSON.parse(options.body);
    return { ok: true, status: 204 };
  });
  const preview = await previewEventDeletion(id, "content");
  assert.equal(await confirmEventDeletion(preview, true), "deleted");
  assert.deepEqual(payload, { event_id: id, scope: "content", counts: { events: 0, contents: 1, jobs: 0 }, confirm: true,
    confirmation_token: confirmation });
});

test("invalid CSRF and rejected deletion never report success", async () => {
  let badToken = false;
  const fetch = mock.method(globalThis, "fetch", async url => {
    if (url.endsWith("/csrf")) return { ok: true, json: async () => ({ csrf: badToken ? "invalid" : csrf }) };
    if (url.endsWith("/deletion-preview")) return { ok: true, status: 200, json: async () => offered };
    return { ok: false, status: 409 };
  });
  const first = await previewEventDeletion(id, "event");
  badToken = true;
  assert.equal(await confirmEventDeletion(first, true), "unknown");
  assert.equal(fetch.mock.calls.filter(call => call.arguments[0].endsWith("/delete-event")).length, 0);
  badToken = false;
  const second = await previewEventDeletion(id, "event");
  assert.equal(await confirmEventDeletion(second, true), "unknown");
  await assert.rejects(confirmEventDeletion(second, true));
});
