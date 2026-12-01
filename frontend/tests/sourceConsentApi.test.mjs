import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { readSources, savePausedSourceConsent, savePausedSourcesConsent } from "../src/sourceConsentApi.ts";

const source = "11111111-1111-4111-8111-111111111111";
const device = "22222222-2222-4222-8222-222222222222";
const selected = { source_id: source, device_id: device, kind: "browser", paused: true, capability: "unverified", revoked: false };
const csrf = "s".repeat(43);
const policy = { version: 2, effective_paused: true, expires_at: 2000,
  allowed: ["old-source"], denied: ["blocked-source"], grants: [{ source: "old-source", scope: "metadata" }] };
afterEach(() => mock.restoreAll());

test("source listing accepts only complete, bounded owner snapshots", async () => {
  const good = { sources: [{ source_id: source, device_id: device, kind: "browser", paused: true, capability: "unverified" }], next_cursor: null };
  const devices = { devices: [{ device_id: device, revoked: false }] };
  let fetch = mock.method(globalThis, "fetch", async (url) => ({ ok: true, json: async () => url.includes("devices") ? devices : good }));
  assert.deepEqual(await readSources(), [{ ...good.sources[0], revoked: false }]);
  assert.ok(fetch.mock.calls.every((call) => call.arguments[1].cache === "no-store"));
  fetch.mock.restore();
  for (const value of [null, {}, { ...good, next_cursor: "more" }, { ...good, sources: [good.sources[0], good.sources[0]] },
    { ...good, sources: [{ ...good.sources[0], kind: "unknown" }] }]) {
    fetch = mock.method(globalThis, "fetch", async (url) => ({ ok: true, json: async () => url.includes("devices") ? devices : value }));
    await assert.rejects(readSources());
    fetch.mock.restore();
  }
});

test("source listing rejects unknown devices and marks revoked devices", async () => {
  const response = { sources: [selected], next_cursor: null };
  for (const [devices, expected] of [[[], null], [[{ device_id: device, revoked: true }], true]]) {
    const fetch = mock.method(globalThis, "fetch", async (url) => ({ ok: true,
      json: async () => url.includes("devices") ? { devices } : response }));
    if (expected === null) await assert.rejects(readSources());
    else assert.equal((await readSources())[0].revoked, expected);
    fetch.mock.restore();
  }
});

test("consent replaces older grants and always saves in paused state", async () => {
  const calls = [];
  mock.method(globalThis, "fetch", async (url, options) => {
    calls.push({ url, options });
    return url === "/api/v1/auth/csrf" ? { ok: true, json: async () => ({ csrf }) } : { ok: true };
  });
  await savePausedSourceConsent(policy, selected, ["metadata", "text"]);
  assert.equal(calls[1].url, "/api/v1/privacy/policy/registered");
  assert.equal(calls[1].options.headers["X-CSRF-Token"], csrf);
  assert.deepEqual(JSON.parse(calls[1].options.body), { version: 2, paused: true, ttl: 86400,
    allowed: [source], denied: ["blocked-source"], grants: [
      { source, scope: "metadata" }, { source, scope: "text" }] });
});

test("denied source, empty scopes, malformed scope and stale response cannot report success", async () => {
  const fetch = mock.method(globalThis, "fetch", async (url) => url === "/api/v1/auth/csrf"
    ? { ok: true, json: async () => ({ csrf }) } : { ok: false, status: 409 });
  for (const [candidate, scopes] of [[{ ...selected, revoked: true }, ["metadata"]], [selected, []], [selected, ["unknown"]],
    [selected, ["text", "text"]], [{ ...selected, source_id: "bad" }, ["metadata"]]]) {
    await assert.rejects(savePausedSourceConsent(policy, candidate, scopes));
  }
  await assert.rejects(savePausedSourceConsent({ ...policy, denied: [source] }, selected, ["metadata"]));
  assert.equal(fetch.mock.callCount(), 0);
  await assert.rejects(savePausedSourceConsent(policy, selected, ["metadata"]));
  assert.equal(fetch.mock.callCount(), 2);
});

test("multiple explicit source choices replace grants together while paused", async () => {
  const second = { ...selected, source_id: "33333333-3333-4333-8333-333333333333", kind: "windows" };
  const calls = [];
  mock.method(globalThis, "fetch", async (url, options) => {
    calls.push({ url, options });
    return url === "/api/v1/auth/csrf" ? { ok: true, json: async () => ({ csrf }) } : { ok: true };
  });
  await savePausedSourcesConsent(policy, [{ source: selected, scopes: ["metadata", "text"] },
    { source: second, scopes: ["metadata"] }]);
  assert.deepEqual(JSON.parse(calls[1].options.body), { version: 2, paused: true, ttl: 86400,
    allowed: [source, second.source_id], denied: ["blocked-source"], grants: [
      { source, scope: "metadata" }, { source, scope: "text" }, { source: second.source_id, scope: "metadata" }] });
});

test("multi-source policy rejects denied, revoked, duplicate and excessive selections before sending", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => { throw new Error("must not send"); });
  const choice = { source: selected, scopes: ["metadata"] };
  const excessive = Array.from({ length: 65 }, (_, i) => ({ ...choice, source: { ...selected,
    source_id: `00000000-0000-4000-8000-${i.toString(16).padStart(12, "0")}` } }));
  for (const choices of [[], [choice, choice], [{ ...choice, source: { ...selected, revoked: true } }],
    [{ ...choice, scopes: ["metadata", "metadata"] }], excessive]) {
    await assert.rejects(savePausedSourcesConsent(policy, choices));
  }
  await assert.rejects(savePausedSourcesConsent({ ...policy, denied: [source] }, [choice]));
  assert.equal(fetch.mock.callCount(), 0);
});
