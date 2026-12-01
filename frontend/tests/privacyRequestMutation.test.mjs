import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { withdrawConsent } from "../src/consentApi.ts";
import { savePausedSourceConsent, savePausedSourcesConsent } from "../src/sourceConsentApi.ts";

const policy = { version: 2, effective_paused: true, expires_at: 1800000000, allowed: [], denied: [], grants: [] };
const source = { source_id: "11111111-1111-4111-8111-111111111111", device_id: "22222222-2222-4222-8222-222222222222",
  kind: "browser", paused: true, capability: "unverified", revoked: false };
afterEach(() => mock.restoreAll());

for (const [label, action] of [["withdraw", () => withdrawConsent(policy)],
  ["source consent", () => savePausedSourceConsent(policy, source, ["metadata"])]]) {
  test(`${label}: delayed mutation is unconfirmed and a retry waits for settlement`, async () => {
    const controller = new AbortController(), delayed = Promise.withResolvers();
    let signal = controller.signal;
    mock.method(AbortSignal, "timeout", () => signal);
    const fetch = mock.method(globalThis, "fetch", async (url) => url === "/api/v1/auth/csrf"
      ? { ok: true, json: async () => ({ csrf: "s".repeat(43) }) } : delayed.promise);
    const running = action();
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(fetch.mock.callCount(), 2);
    controller.abort();
    await assert.rejects(running);
    await assert.rejects(action());
    assert.equal(fetch.mock.callCount(), 2);
    delayed.resolve({ ok: true });
    await new Promise((resolve) => setImmediate(resolve));
    signal = new AbortController().signal;
    await action();
    assert.equal(fetch.mock.callCount(), 4);
  });
}

test("source consent sends the validated snapshot even if caller state changes during CSRF", async () => {
  const delayed = Promise.withResolvers(), selected = { ...source }, scopes = ["metadata"], denied = [];
  const candidate = { ...policy, denied };
  let payload;
  mock.method(globalThis, "fetch", async (url, options) => {
    if (url === "/api/v1/auth/csrf") return delayed.promise;
    payload = JSON.parse(options.body);
    return { ok: true };
  });
  const running = savePausedSourcesConsent(candidate, [{ source: selected, scopes }]);
  await new Promise((resolve) => setImmediate(resolve));
  selected.source_id = "33333333-3333-4333-8333-333333333333";
  scopes.push("text");
  denied.push("synthetic-denied");
  candidate.version = 3;
  delayed.resolve({ ok: true, json: async () => ({ csrf: "s".repeat(43) }) });
  await running;
  assert.deepEqual(payload, { version: 2, paused: true, ttl: 86400,
    allowed: [source.source_id], denied: [], grants: [{ source: source.source_id, scope: "metadata" }] });
});

test("withdrawal preserves the policy snapshot while awaiting CSRF", async () => {
  const delayed = Promise.withResolvers(), denied = ["synthetic-denied"], candidate = { ...policy, denied };
  let payload;
  mock.method(globalThis, "fetch", async (url, options) => {
    if (url === "/api/v1/auth/csrf") return delayed.promise;
    payload = JSON.parse(options.body);
    return { ok: true };
  });
  const running = withdrawConsent(candidate);
  await new Promise((resolve) => setImmediate(resolve));
  denied.length = 0;
  candidate.version = 3;
  delayed.resolve({ ok: true, json: async () => ({ csrf: "s".repeat(43) }) });
  await running;
  assert.deepEqual(payload, { version: 2, paused: true, ttl: 1,
    allowed: [], denied: ["synthetic-denied"], grants: [] });
});
