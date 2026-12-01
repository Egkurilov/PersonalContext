import assert from "node:assert/strict";
import { test } from "node:test";
import { createPairing } from "../../extensions/browser/pairing/worker.mjs";

const id = "22222222-2222-4222-8222-222222222222", token = "t".repeat(43);
const source = "33333333-3333-4333-8333-333333333333";
const snapshot = () => ({ policy_version: 2, expires_at: 1700000000, paused: true, collection_enabled: false,
  sources: [{ source_id: source, kind: "browser", revision: 1, owner_paused: true,
    paused: true, capability: "unverified", scopes: [] }] });
const json = (value) => new Response(JSON.stringify(value), { status: 200, headers: { "Content-Type": "application/json" } });
const session = { setAccessLevel: async () => {}, get: async () => ({ credential: { device_id: id, token } }) };

test("reads device config through fixed loopback and reveals only disabled state", async () => {
  const requests = [];
  const api = createPairing(session, async (url, init) => { requests.push([url, init]); return json(snapshot()); });
  assert.equal(await api.configuration(), true);
  assert.equal(requests[0][0], "http://127.0.0.1:17890/api/v1/device/config");
  assert.equal(requests[0][1].method, "POST");
  assert.equal(requests[0][1].body, "{}");
  assert.equal(requests[0][1].headers.Authorization, `Bearer ${token}`);
  assert.equal(requests[0][1].headers["X-Device-Id"], id);
  assert.equal(requests[0][1].credentials, "omit");
});

test("rejects enabled collection, malformed config and authorization failures", async () => {
  for (const value of [
    { ...snapshot(), collection_enabled: true },
    { ...snapshot(), sources: [{ ...snapshot().sources[0], scopes: ["metadata"] }] },
    { ...snapshot(), sources: [snapshot().sources[0], snapshot().sources[0]] },
    { ...snapshot(), expires_at: -1 },
    { ...snapshot(), extra: "unexpected" },
  ]) {
    const api = createPairing(session, async () => json(value));
    assert.equal(await api.configuration(), false);
  }
  assert.equal(await createPairing(session, async () => new Response(null, { status: 401 })).configuration(), false);
  let calls = 0;
  const empty = { ...session, get: async () => ({}) };
  assert.equal(await createPairing(empty, async () => { calls++; return json(snapshot()); }).configuration(), false);
  assert.equal(calls, 0);
});
