import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { readRetentionClockStatus, recoverRetentionClock } from "../src/retentionClockApi.ts";

afterEach(() => mock.restoreAll());

test("clock status accepts only known owner snapshots", async () => {
  for (const state of ["clock_error", "restart_required", "unavailable"]) {
    const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => ({ state }) }));
    assert.equal(await readRetentionClockStatus(), state);
    assert.equal(fetch.mock.calls[0].arguments[1].cache, "no-store");
    fetch.mock.restore();
  }
  for (const value of [null, [], {}, { state: "unknown" }, { state: "clock_error", extra: true }]) {
    const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => value }));
    await assert.rejects(readRetentionClockStatus());
    fetch.mock.restore();
  }
});

test("recovery obtains CSRF and requires confirmation and committed response", async () => {
  const fetch = mock.method(globalThis, "fetch", async url => url === "/api/v1/auth/csrf"
    ? { ok: true, json: async () => ({ csrf: "s".repeat(43) }) } : { ok: true, status: 204 });
  await recoverRetentionClock();
  const [url, options] = fetch.mock.calls[1].arguments;
  assert.equal(url, "/api/v1/privacy/retention/clock/recover");
  assert.equal(options.headers["X-CSRF-Token"], "s".repeat(43));
  assert.equal(options.headers["X-PC-Confirmation"], "verified-system-time");
  assert.equal(options.body, undefined);
  fetch.mock.restore();
  for (const result of [{ ok: false, status: 409 }, { ok: true, status: 200 }]) {
    const next = mock.method(globalThis, "fetch", async url => url === "/api/v1/auth/csrf"
      ? { ok: true, json: async () => ({ csrf: "s".repeat(43) }) } : result);
    await assert.rejects(recoverRetentionClock());
    next.mock.restore();
  }
});

test("invalid CSRF and a timeout before CSRF prevent the recovery POST", async () => {
  let fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => ({ csrf: "bad" }) }));
  await assert.rejects(recoverRetentionClock());
  assert.equal(fetch.mock.callCount(), 1);
  fetch.mock.restore();
  const controller = new AbortController();
  mock.method(AbortSignal, "timeout", () => controller.signal);
  let release;
  const pending = new Promise(resolve => { release = resolve; });
  fetch = mock.method(globalThis, "fetch", async () => pending);
  const attempt = recoverRetentionClock();
  await new Promise(resolve => setImmediate(resolve));
  controller.abort();
  await assert.rejects(attempt);
  await assert.rejects(recoverRetentionClock());
  release({ ok: true, json: async () => ({ csrf: "s".repeat(43) }) });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(fetch.mock.callCount(), 1);
});
