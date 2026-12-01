import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { readConsent, withdrawConsent } from "../src/consentApi.ts";
import { pauseCapture, readPauseState } from "../src/privacyPauseApi.ts";
import { readSources, savePausedSourceConsent } from "../src/sourceConsentApi.ts";

const csrf = "s".repeat(43);
const policy = { version: 2, effective_paused: true, expires_at: 1800000000,
  allowed: [], denied: [], grants: [] };
const source = { source_id: "11111111-1111-4111-8111-111111111111", device_id: "22222222-2222-4222-8222-222222222222",
  kind: "browser", paused: true, capability: "unverified", revoked: false };
const turn = () => new Promise((resolve) => setImmediate(resolve));
const outcome = (promise) => Promise.race([
  promise.then(() => "success", () => "unconfirmed"),
  new Promise((resolve) => setTimeout(() => resolve("hung"), 100)),
]);
afterEach(() => mock.restoreAll());

for (const [label, action] of [["pause", pauseCapture], ["withdraw", () => withdrawConsent(policy)],
  ["source consent", () => savePausedSourceConsent(policy, source, ["metadata"])]]) {
  for (const stage of ["csrf-response", "csrf-body"]) {
    test(`${label}: late ${stage} cannot start a mutation`, async () => {
      const controller = new AbortController(), delayed = Promise.withResolvers();
      mock.method(AbortSignal, "timeout", () => controller.signal);
      const fetch = mock.method(globalThis, "fetch", async () => stage === "csrf-response"
        ? delayed.promise : { ok: true, json: () => delayed.promise });
      const running = action();
      await turn();
      controller.abort();
      const result = await outcome(running);
      delayed.resolve(stage === "csrf-response" ? { ok: true, json: async () => ({ csrf }) } : { csrf });
      await turn();
      assert.equal(result, "unconfirmed");
      assert.equal(fetch.mock.callCount(), 1);
    });
  }
}

test("source loading times out if the device snapshot does not settle", async () => {
  const controller = new AbortController(), delayed = Promise.withResolvers();
  mock.method(AbortSignal, "timeout", () => controller.signal);
  const fetch = mock.method(globalThis, "fetch", async (url) => url.includes("devices") ? delayed.promise
    : { ok: true, json: async () => ({ sources: [], next_cursor: null }) });
  const running = readSources();
  await turn();
  controller.abort();
  const result = await outcome(running);
  delayed.resolve({ ok: true, json: async () => ({ devices: [] }) });
  await turn();
  assert.equal(result, "unconfirmed");
  assert.equal(fetch.mock.callCount(), 2);
});

test("failed source request retains the slot while device loading remains unsettled", async () => {
  const controller = new AbortController(), delayed = Promise.withResolvers();
  mock.method(AbortSignal, "timeout", () => controller.signal);
  const fetch = mock.method(globalThis, "fetch", async (url) => {
    if (url.includes("devices")) return delayed.promise;
    throw new Error("synthetic failure");
  });
  const running = readSources();
  await turn();
  controller.abort();
  assert.equal(await outcome(running), "unconfirmed");
  assert.equal(await outcome(readSources()), "unconfirmed");
  assert.equal(fetch.mock.callCount(), 2);
  delayed.resolve({ ok: true, json: async () => ({ devices: [] }) });
  await turn();
});

test("an already dispatched pause stays unconfirmed and keeps its slot until settled", async () => {
  const controller = new AbortController(), delayed = Promise.withResolvers();
  let signal = controller.signal;
  mock.method(AbortSignal, "timeout", () => signal);
  const fetch = mock.method(globalThis, "fetch", async (url) => url === "/api/v1/auth/csrf"
    ? { ok: true, json: async () => ({ csrf }) } : delayed.promise);
  const running = pauseCapture();
  await turn();
  assert.equal(fetch.mock.callCount(), 2);
  controller.abort();
  const result = await outcome(running);
  const retry = outcome(pauseCapture());
  assert.equal(await retry, "unconfirmed");
  assert.equal(fetch.mock.callCount(), 2);
  delayed.resolve({ ok: true, status: 204 });
  await turn();
  assert.equal(result, "unconfirmed");
  signal = new AbortController().signal;
  await pauseCapture();
  assert.equal(fetch.mock.callCount(), 4);
});

for (const read of [readConsent, readPauseState]) {
  test(`${read.name}: delayed response body becomes unavailable`, async () => {
    const controller = new AbortController(), delayed = Promise.withResolvers();
    mock.method(AbortSignal, "timeout", () => controller.signal);
    mock.method(globalThis, "fetch", async () => ({ ok: true, json: () => delayed.promise }));
    const running = read();
    await turn();
    controller.abort();
    const result = await outcome(running);
    delayed.resolve(policy);
    await turn();
    assert.equal(result, "unconfirmed");
  });
}
