import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";

import { pauseCapture, readPauseState } from "../src/privacyPauseApi.ts";

const csrf = "s".repeat(43);
afterEach(() => mock.restoreAll());

test("reads only a validated effective pause state without caching", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => ({ effective_paused: true }) }));
  assert.equal(await readPauseState(), true);
  assert.equal(fetch.mock.calls[0].arguments[0], "/api/v1/privacy/policy");
  assert.equal(fetch.mock.calls[0].arguments[1].cache, "no-store");
  fetch.mock.restore();
  for (const value of [null, {}, { effective_paused: "false" }, { effective_paused: 0 }]) {
    const request = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => value }));
    await assert.rejects(readPauseState());
    request.mock.restore();
  }
});

test("pause refreshes CSRF and reports success only after committed response", async () => {
  const calls = [];
  mock.method(globalThis, "fetch", async (url, options) => {
    calls.push({ url, options });
    return url === "/api/v1/auth/csrf" ? { ok: true, json: async () => ({ csrf }) }
      : { ok: true, status: 204 };
  });
  await pauseCapture();
  assert.deepEqual(calls.map((item) => item.url), ["/api/v1/auth/csrf", "/api/v1/privacy/pause"]);
  assert.equal(calls[1].options.method, "POST");
  assert.equal(calls[1].options.headers["X-CSRF-Token"], csrf);
  assert.equal(calls[1].options.cache, "no-store");
  assert.equal(calls[1].options.body, undefined);
});

test("failed CSRF or pause never reports success", async () => {
  for (const response of [{ ok: false }, { ok: true, json: async () => ({ csrf: 7 }) }]) {
    const fetch = mock.method(globalThis, "fetch", async () => response);
    await assert.rejects(pauseCapture());
    assert.equal(fetch.mock.callCount(), 1);
    fetch.mock.restore();
  }
  const fetch = mock.method(globalThis, "fetch", async (url) => url === "/api/v1/auth/csrf"
    ? { ok: true, json: async () => ({ csrf }) } : { ok: false, status: 503 });
  await assert.rejects(pauseCapture());
  assert.equal(fetch.mock.callCount(), 2);
});
