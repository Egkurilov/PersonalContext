import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";

import { mutate, readConfig } from "../src/privateNetworkApi.ts";

afterEach(() => mock.restoreAll());

test("configuration read is local and never cached", async () => {
  const fetch = mock.method(globalThis, "fetch", async () => ({
    ok: true, json: async () => ({ configured: false, revision: 0, enabled: false }),
  }));
  assert.equal((await readConfig()).enabled, false);
  assert.equal(fetch.mock.calls[0].arguments[0], "/api/v1/network/private/config");
  assert.equal(fetch.mock.calls[0].arguments[1].cache, "no-store");
});

test("each mutation uses a fresh CSRF token and limits secret to the config request", async () => {
  const calls = [];
  let serial = 0;
  mock.method(globalThis, "fetch", async (url, options) => {
    calls.push({ url, options });
    return url === "/api/v1/auth/csrf"
      ? { ok: true, json: async () => ({ csrf: `synthetic-${++serial}` }) }
      : { ok: true };
  });
  await mutate("config", { revision: 0, passphrase: "synthetic-key-password" });
  await mutate("start", { revision: 1 });
  await mutate("stop");
  assert.deepEqual(calls.map((call) => call.url), [
    "/api/v1/auth/csrf", "/api/v1/network/private/config",
    "/api/v1/auth/csrf", "/api/v1/network/private/start",
    "/api/v1/auth/csrf", "/api/v1/network/private/stop",
  ]);
  for (let i = 0; i < 3; i++) {
    assert.equal(calls[2 * i].options.body, undefined);
    assert.equal(calls[2 * i + 1].options.headers["X-CSRF-Token"], `synthetic-${i + 1}`);
    assert.equal(calls[2 * i + 1].options.cache, "no-store");
  }
  assert.equal(JSON.parse(calls[1].options.body).passphrase, "synthetic-key-password");
  assert.equal(calls[5].options.body, undefined);
});

test("failed or malformed CSRF response never sends the settings payload", async () => {
  for (const response of [{ ok: false }, { ok: true, json: async () => ({ csrf: 7 }) }]) {
    const fetch = mock.method(globalThis, "fetch", async () => response);
    await assert.rejects(mutate("config", { passphrase: "synthetic-key-password" }));
    assert.equal(fetch.mock.callCount(), 1);
    assert.equal(fetch.mock.calls[0].arguments[0], "/api/v1/auth/csrf");
    fetch.mock.restore();
  }
});

test("cancelled start cannot be sent after a delayed CSRF response", async () => {
  let release;
  const fetch = mock.method(globalThis, "fetch", (url) => url === "/api/v1/auth/csrf"
    ? new Promise((resolve) => { release = resolve; }) : Promise.resolve({ ok: true }));
  const abort = new AbortController();
  const pending = mutate("start", { revision: 1 }, abort.signal);
  abort.abort();
  release({ ok: true, json: async () => ({ csrf: "synthetic-token" }) });
  await assert.rejects(pending, { name: "AbortError" });
  assert.equal(fetch.mock.callCount(), 1);
  assert.equal(fetch.mock.calls[0].arguments[0], "/api/v1/auth/csrf");
});

test("cancelled start cannot be sent after delayed CSRF decoding", async () => {
  let release;
  const fetch = mock.method(globalThis, "fetch", async () => ({
    ok: true, json: () => new Promise((resolve) => { release = resolve; }),
  }));
  const abort = new AbortController();
  const pending = mutate("start", { revision: 1 }, abort.signal);
  await Promise.resolve();
  abort.abort();
  release({ csrf: "synthetic-token" });
  await assert.rejects(pending, { name: "AbortError" });
  assert.equal(fetch.mock.callCount(), 1);
});
