import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { loginOwner, logoutOwner, readOwnerState } from "../src/ownerAccessApi.ts";

const csrf = "s".repeat(43), candidate = "synthetic owner password";
const turn = () => new Promise(resolve => setImmediate(resolve));
afterEach(() => mock.restoreAll());

test("session status accepts only confirmed owner or unauthorized", async () => {
  let response = { ok: true, status: 200, json: async () => ({ role: "owner" }) };
  const fetch = mock.method(globalThis, "fetch", async () => response);
  assert.equal(await readOwnerState(), "in");
  response = { ok: false, status: 401 };
  assert.equal(await readOwnerState(), "out");
  for (const bad of [{ ok: false, status: 503 }, { ok: true, status: 200, json: async () => ({ role: "device" }) },
    { ok: true, status: 200, json: async () => ({ role: "owner", extra: true }) }]) {
    response = bad;
    await assert.rejects(readOwnerState());
  }
  assert.equal(fetch.mock.calls[0].arguments[1].cache, "no-store");
});

test("login recognizes exact outcomes and sends a synthetic password only in body", async () => {
  let status = 200;
  const fetch = mock.method(globalThis, "fetch", async () => ({ ok: status === 200, status }));
  assert.equal(await loginOwner(candidate), "accepted");
  status = 401; assert.equal(await loginOwner(candidate), "invalid");
  status = 429; assert.equal(await loginOwner(candidate), "limited");
  status = 500; await assert.rejects(loginOwner(candidate));
  assert.equal(fetch.mock.calls[0].arguments[0], "/api/v1/auth/login");
  assert.deepEqual(JSON.parse(fetch.mock.calls[0].arguments[1].body), { password: candidate });
});

test("logout requires a fresh valid CSRF and a confirmed 204", async () => {
  const calls = [];
  mock.method(globalThis, "fetch", async (url, options) => {
    calls.push({ url, options });
    return url.endsWith("/csrf") ? { ok: true, status: 200, json: async () => ({ csrf }) } : { ok: true, status: 204 };
  });
  assert.equal(await logoutOwner(), "out");
  assert.deepEqual(calls.map(x => x.url), ["/api/v1/auth/csrf", "/api/v1/auth/logout"]);
  assert.equal(calls[1].options.headers["X-CSRF-Token"], csrf);
});

test("missing session or malformed CSRF cannot send logout", async () => {
  let response = { ok: false, status: 401 };
  const fetch = mock.method(globalThis, "fetch", async () => response);
  assert.equal(await logoutOwner(), "out");
  response = { ok: true, status: 200, json: async () => ({ csrf: "invalid" }) };
  await assert.rejects(logoutOwner());
  assert.equal(fetch.mock.callCount(), 2);
});

test("a delayed session body cannot report a stale signed-in state", async () => {
  const controller = new AbortController(), delayed = Promise.withResolvers();
  mock.method(AbortSignal, "timeout", () => controller.signal);
  mock.method(globalThis, "fetch", async () => ({ ok: true, status: 200, json: () => delayed.promise }));
  const running = readOwnerState();
  await turn(); controller.abort();
  await assert.rejects(running);
  delayed.resolve({ role: "owner" });
  await turn();
});

test("delayed login is unconfirmed and excludes further changes until settled", async () => {
  const controller = new AbortController(), delayed = Promise.withResolvers();
  mock.method(AbortSignal, "timeout", () => controller.signal);
  const fetch = mock.method(globalThis, "fetch", async () => delayed.promise);
  const running = loginOwner(candidate);
  await turn(); controller.abort();
  await assert.rejects(running);
  await assert.rejects(logoutOwner());
  assert.equal(fetch.mock.callCount(), 1);
  delayed.resolve({ ok: true, status: 200 });
  await turn();
});

test("late CSRF after timeout never sends logout", async () => {
  const controller = new AbortController(), delayed = Promise.withResolvers();
  mock.method(AbortSignal, "timeout", () => controller.signal);
  const fetch = mock.method(globalThis, "fetch", async () => delayed.promise);
  const running = logoutOwner();
  await turn(); controller.abort();
  await assert.rejects(running);
  delayed.resolve({ ok: true, status: 200, json: async () => ({ csrf }) });
  await turn();
  assert.equal(fetch.mock.callCount(), 1);
});

test("an unconfirmed logout never becomes a confirmed result", async () => {
  const controller = new AbortController(), delayed = Promise.withResolvers();
  mock.method(AbortSignal, "timeout", () => controller.signal);
  const fetch = mock.method(globalThis, "fetch", async url => url.endsWith("/csrf")
    ? { ok: true, status: 200, json: async () => ({ csrf }) } : delayed.promise);
  const running = logoutOwner();
  await turn(); controller.abort();
  await assert.rejects(running);
  await assert.rejects(loginOwner(candidate));
  assert.equal(fetch.mock.callCount(), 2);
  delayed.resolve({ ok: true, status: 204 });
  await turn();
});
