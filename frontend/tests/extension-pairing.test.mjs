import assert from "node:assert/strict";
import { test } from "node:test";
import { createPairing } from "../../extensions/browser/pairing/worker.mjs";

const code = "c".repeat(43), token = "t".repeat(43), id = "22222222-2222-4222-8222-222222222222";
function fixture() {
  let state = {}, restricted = false;
  const session = {
    setAccessLevel: async ({ accessLevel }) => { assert.equal(accessLevel, "TRUSTED_CONTEXTS"); restricted = true; },
    get: async () => state,
    set: async (value) => { assert.equal(restricted, true); state = value; },
    remove: async () => { state = {}; },
  };
  return { session, read: () => state };
}
const json = (value) => new Response(JSON.stringify(value), { status: 200, headers: { "Content-Type": "application/json" } });

test("enrolls and checks heartbeat without exposing the device credential", async () => {
  const { session, read } = fixture(), requests = [];
  const api = createPairing(session, async (url, init) => {
    requests.push([url, init]);
    return url.endsWith("/enroll") ? json({ device_id: id, token }) : new Response(null, { status: 204 });
  });
  assert.equal(await api.enroll(code), true);
  assert.deepEqual(read(), { credential: { device_id: id, token } });
  assert.equal(await api.heartbeat(), true);
  assert.equal(requests[0][0], "http://127.0.0.1:17890/api/v1/devices/enroll");
  assert.equal(requests[1][0], "http://127.0.0.1:17890/api/v1/device/heartbeat");
  assert.equal(requests[0][1].credentials, "omit");
  assert.equal(requests[1][1].headers.Authorization, `Bearer ${token}`);
  assert.equal(await api.disconnect(), true);
  assert.deepEqual(read(), {});
});

test("invalid codes, malformed results and inaccessible session storage fail closed", async () => {
  const { session, read } = fixture();
  let calls = 0;
  const api = createPairing(session, async () => { calls++; return json({ device_id: id, token: "invalid" }); });
  assert.equal(await api.enroll("not-a-code"), false);
  assert.equal(calls, 0);
  assert.equal(await api.enroll(code), false);
  assert.deepEqual(read(), {});
  session.setAccessLevel = async () => { throw new Error("synthetic secret"); };
  assert.equal(await api.enroll(code), false);
  assert.equal(calls, 1);
});

test("a denied heartbeat or a corrupted credential never reports connected", async () => {
  const { session } = fixture();
  let calls = 0;
  const api = createPairing(session, async () => { calls++; return new Response(null, { status: 401 }); });
  assert.equal(await api.heartbeat(), false);
  assert.equal(calls, 0);
  await session.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" });
  await session.set({ credential: { device_id: id, token } });
  assert.equal(await api.heartbeat(), false);
  assert.equal(calls, 1);
});

test("enrollment rejects oversized responses and a concurrent request", async () => {
  const { session, read } = fixture();
  let release;
  const pending = new Promise((resolve) => { release = resolve; });
  const api = createPairing(session, async () => pending);
  const first = api.enroll(code);
  assert.equal(await api.enroll(code), false);
  release(json({ device_id: id, token, padding: "x".repeat(5000) }));
  assert.equal(await first, false);
  assert.deepEqual(read(), {});
});

test("existing credentials cannot be silently replaced by enrollment", async () => {
  const { session } = fixture();
  await session.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" });
  await session.set({ credential: { device_id: id, token } });
  let calls = 0;
  const api = createPairing(session, async () => { calls++; return json({ device_id: id, token }); });
  assert.equal(await api.enroll(code), false);
  assert.equal(calls, 0);
});

test("local status distinguishes missing, valid and corrupted session data without network", async () => {
  const { session } = fixture();
  let calls = 0;
  const api = createPairing(session, async () => { calls++; throw new Error(); });
  assert.equal(await api.state(), "unpaired");
  await session.set({ credential: { device_id: id, token } });
  assert.equal(await api.state(), "paired");
  await session.set({ credential: { device_id: id, token: "invalid" } });
  assert.equal(await api.state(), "unavailable");
  session.get = async () => { throw new Error("synthetic secret"); };
  assert.equal(await api.state(), "unavailable");
  assert.equal(calls, 0);
});
