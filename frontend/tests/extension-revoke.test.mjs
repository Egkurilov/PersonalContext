import assert from "node:assert/strict";
import { test } from "node:test";
import { createPairing } from "../../extensions/browser/pairing/worker.mjs";

const id = "22222222-2222-4222-8222-222222222222", token = "t".repeat(43);
function fixture() {
  let state = { credential: { device_id: id, token } };
  return { session: { setAccessLevel: async () => {}, get: async () => state,
    remove: async () => { state = {}; } }, read: () => state };
}

test("successful self revocation removes the local session only after confirmation", async () => {
  const { session, read } = fixture(), requests = [];
  const api = createPairing(session, async (url, init) => {
    requests.push([url, init]);
    assert.ok(read().credential);
    return new Response(null, { status: 204 });
  });
  assert.equal(await api.revoke(), true);
  assert.deepEqual(read(), {});
  assert.equal(requests[0][0], "http://127.0.0.1:17890/api/v1/device/revoke");
  assert.equal(requests[0][1].headers.Authorization, `Bearer ${token}`);
  assert.deepEqual(JSON.parse(requests[0][1].body), { device_id: id });
});

test("failed or uncertain revocation retains the local credential", async () => {
  for (const fetcher of [async () => new Response(null, { status: 401 }), async () => { throw new Error("synthetic"); }]) {
    const { session, read } = fixture();
    assert.equal(await createPairing(session, fetcher).revoke(), false);
    assert.deepEqual(read().credential, { device_id: id, token });
  }
});
