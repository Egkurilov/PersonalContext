import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { readDevices, revokeDevice } from "../src/deviceAccessApi.ts";

const device = "14a74000-0000-4000-8000-000000000001", csrf = "s".repeat(43);
const turn = () => new Promise((resolve) => setImmediate(resolve));
const outcome = (promise) => Promise.race([
  promise.then(() => "success", () => "unconfirmed"),
  new Promise((resolve) => setTimeout(() => resolve("hung"), 100)),
]);
afterEach(() => mock.restoreAll());

for (const stage of ["response", "body"]) {
  test(`late CSRF ${stage} cannot start device revocation`, async () => {
    const controller = new AbortController(), delayed = Promise.withResolvers();
    mock.method(AbortSignal, "timeout", () => controller.signal);
    const fetch = mock.method(globalThis, "fetch", async () => stage === "response"
      ? delayed.promise : { ok: true, json: () => delayed.promise });
    const running = revokeDevice(device);
    await turn();
    controller.abort();
    const result = await outcome(running);
    delayed.resolve(stage === "response" ? { ok: true, json: async () => ({ csrf }) } : { csrf });
    await turn();
    assert.equal(result, "unconfirmed");
    assert.equal(fetch.mock.callCount(), 1);
  });
}

test("sent revoke remains unconfirmed and its slot is retained until settled", async () => {
  const controller = new AbortController(), delayed = Promise.withResolvers();
  let signal = controller.signal;
  mock.method(AbortSignal, "timeout", () => signal);
  const fetch = mock.method(globalThis, "fetch", async (url) => url === "/api/v1/auth/csrf"
    ? { ok: true, json: async () => ({ csrf }) } : delayed.promise);
  const running = revokeDevice(device);
  await turn();
  assert.equal(fetch.mock.callCount(), 2);
  controller.abort();
  const result = await outcome(running);
  assert.equal(await outcome(revokeDevice(device)), "unconfirmed");
  assert.equal(fetch.mock.callCount(), 2);
  delayed.resolve({ ok: true, status: 204 });
  await turn();
  assert.equal(result, "unconfirmed");
  signal = new AbortController().signal;
  await revokeDevice(device);
  assert.equal(fetch.mock.callCount(), 4);
});

test("standalone device read times out without accumulating stalled requests", async () => {
  const controller = new AbortController(), delayed = Promise.withResolvers();
  let signal = controller.signal;
  mock.method(AbortSignal, "timeout", () => signal);
  const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: () => delayed.promise }));
  const running = readDevices();
  await turn();
  controller.abort();
  const result = await outcome(running);
  assert.equal(await outcome(readDevices()), "unconfirmed");
  assert.equal(fetch.mock.callCount(), 1);
  delayed.resolve({ devices: [] });
  await turn();
  assert.equal(result, "unconfirmed");
  signal = new AbortController().signal;
  assert.deepEqual(await readDevices(), []);
  assert.equal(fetch.mock.callCount(), 2);
});

test("standalone and caller-scoped device reads can run together", async () => {
  const first = Promise.withResolvers();
  let count = 0;
  mock.method(globalThis, "fetch", async () => ++count === 1 ? first.promise
    : { ok: true, json: async () => ({ devices: [] }) });
  const standalone = readDevices();
  await turn();
  assert.deepEqual(await readDevices(new AbortController().signal), []);
  first.resolve({ ok: true, json: async () => ({ devices: [] }) });
  assert.deepEqual(await standalone, []);
});
