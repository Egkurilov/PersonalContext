import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { readConsent, withdrawConsent } from "../src/consentApi.ts";

const csrf = "s".repeat(43);
const policy = { version: 2, effective_paused: false, expires_at: 1800000000,
  allowed: ["synthetic-source"], denied: ["synthetic-blocked"],
  grants: [{ source: "synthetic-source", scope: "metadata" }] };
afterEach(() => mock.restoreAll());

test("reads validated owner policy without caching", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => policy }));
  assert.deepEqual(await readConsent(), policy);
  assert.equal(fetch.mock.calls[0].arguments[1].cache, "no-store");
  fetch.mock.restore();
  for (const value of [null, {}, { ...policy, version: 0 }, { ...policy, denied: "bad" },
    { ...policy, grants: [{ source: "x", scope: "unknown" }] }]) {
    const request = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => value }));
    await assert.rejects(readConsent());
    request.mock.restore();
  }
});

test("withdrawal uses fresh CSRF, current revision and preserves deny rules", async () => {
  const calls = [];
  mock.method(globalThis, "fetch", async (url, options) => {
    calls.push({ url, options });
    return url === "/api/v1/auth/csrf" ? { ok: true, json: async () => ({ csrf }) } : { ok: true };
  });
  await withdrawConsent(policy);
  assert.deepEqual(calls.map((call) => call.url), ["/api/v1/auth/csrf", "/api/v1/privacy/policy"]);
  assert.equal(calls[1].options.headers["X-CSRF-Token"], csrf);
  assert.deepEqual(JSON.parse(calls[1].options.body), { version: 2, paused: true, ttl: 1,
    allowed: [], denied: ["synthetic-blocked"], grants: [] });
});

test("bad CSRF and failed writes never report withdrawal", async () => {
  for (const first of [{ ok: false }, { ok: true, json: async () => ({ csrf: "invalid" }) }]) {
    const fetch = mock.method(globalThis, "fetch", async () => first);
    await assert.rejects(withdrawConsent(policy));
    assert.equal(fetch.mock.callCount(), 1);
    fetch.mock.restore();
  }
  const fetch = mock.method(globalThis, "fetch", async (url) => url === "/api/v1/auth/csrf"
    ? { ok: true, json: async () => ({ csrf }) } : { ok: false, status: 409 });
  await assert.rejects(withdrawConsent(policy));
  assert.equal(fetch.mock.callCount(), 2);
});
