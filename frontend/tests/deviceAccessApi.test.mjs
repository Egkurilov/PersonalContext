import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { readDevices, revokeDevice } from "../src/deviceAccessApi.ts";

const device = "14a74000-0000-4000-8000-000000000001";
const csrf = "s".repeat(43);
afterEach(() => mock.restoreAll());

test("device list is owner-only, no-store and strips unrelated fields", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => ({ devices: [
    { device_id: device, revoked: false, scope_mask: 7, token: "synthetic-unexpected-secret" },
  ] }) }));
  assert.deepEqual(await readDevices(), [{ device_id: device, revoked: false }]);
  assert.equal(fetch.mock.calls[0].arguments[0], "/api/v1/devices");
  assert.equal(fetch.mock.calls[0].arguments[1].cache, "no-store");
});

test("invalid and ambiguous device records fail closed", async () => {
  for (const devices of [null, {}, [{ device_id: "../invalid", revoked: false }],
    [{ device_id: device, revoked: "false" }], [{ device_id: device, revoked: false }, { device_id: device, revoked: true }]]) {
    const request = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => ({ devices }) }));
    await assert.rejects(readDevices());
    request.mock.restore();
  }
});

test("revoke requires valid identity and fresh CSRF, with no token in URL", async () => {
  const calls = [];
  mock.method(globalThis, "fetch", async (url, options) => {
    calls.push({ url, options });
    return url === "/api/v1/auth/csrf" ? { ok: true, json: async () => ({ csrf }) } : { ok: true, status: 204 };
  });
  await assert.rejects(revokeDevice("../invalid"));
  assert.equal(calls.length, 0);
  await revokeDevice(device);
  assert.deepEqual(calls.map((call) => call.url), ["/api/v1/auth/csrf", `/api/v1/devices/${device}/revoke`]);
  assert.equal(calls[1].options.headers["X-CSRF-Token"], csrf);
  assert.equal(calls[1].options.cache, "no-store");
  assert.equal(calls[1].options.body, undefined);
});

test("failed CSRF or revoke is never reported as success", async () => {
  for (const response of [{ ok: false }, { ok: true, json: async () => ({ csrf: 7 }) }]) {
    const request = mock.method(globalThis, "fetch", async () => response);
    await assert.rejects(revokeDevice(device));
    assert.equal(request.mock.callCount(), 1);
    request.mock.restore();
  }
  const request = mock.method(globalThis, "fetch", async (url) => url === "/api/v1/auth/csrf"
    ? { ok: true, json: async () => ({ csrf }) } : { ok: false, status: 403 });
  await assert.rejects(revokeDevice(device));
  assert.equal(request.mock.callCount(), 2);
});
