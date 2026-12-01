import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { initializeDeletionJournal, readJournalEligibility, readRetentionStatus } from "../src/retentionStatusApi.ts";

afterEach(() => mock.restoreAll());

test("reads only recognized owner status snapshots without caching", async () => {
  for (const state of ["unconfigured", "deferred", "scheduled"]) {
    const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => ({ state }) }));
    assert.equal(await readRetentionStatus(), state);
    const [url, options] = fetch.mock.calls[0].arguments;
    assert.equal(url, "/api/v1/privacy/retention/status");
    assert.equal(options.cache, "no-store");
    assert.equal(options.credentials, "same-origin");
    fetch.mock.restore();
  }
});

test("rejects malformed, unexpected or unavailable states", async () => {
  for (const value of [null, {}, [], { state: "unknown" }, { state: "scheduled", extra: "synthetic" }]) {
    const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => value }));
    await assert.rejects(readRetentionStatus());
    fetch.mock.restore();
  }
  mock.method(globalThis, "fetch", async () => ({ ok: false, status: 503 }));
  await assert.rejects(readRetentionStatus());
});

test("journal eligibility accepts only bounded owner snapshots", async () => {
  for (const state of ["ready", "not_fresh", "nonempty", "occupied"]) {
    const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => ({ state }) }));
    assert.equal(await readJournalEligibility(), state);
    assert.equal(fetch.mock.calls[0].arguments[0], "/api/v1/privacy/deletion-journal/eligibility");
    assert.equal(fetch.mock.calls[0].arguments[1].cache, "no-store");
    fetch.mock.restore();
  }
  for (const value of [null, {}, { state: "unknown" }, { state: "ready", extra: true }]) {
    const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => value }));
    await assert.rejects(readJournalEligibility());
    fetch.mock.restore();
  }
});

test("journal setup uses a fresh CSRF token and accepts only committed 204", async () => {
  const calls = [];
  mock.method(globalThis, "fetch", async (url, options) => {
    calls.push({ url, options });
    return url === "/api/v1/auth/csrf" ? { ok: true, json: async () => ({ csrf: "s".repeat(43) }) }
      : { ok: true, status: 204 };
  });
  await initializeDeletionJournal();
  assert.equal(calls[0].url, "/api/v1/auth/csrf");
  assert.equal(calls[1].url, "/api/v1/privacy/deletion-journal");
  assert.equal(calls[1].options.headers["X-CSRF-Token"], "s".repeat(43));
  assert.equal(calls[1].options.cache, "no-store");
  assert.equal(calls[1].options.redirect, "error");
  assert.equal(calls[1].options.body, undefined);
});

test("invalid CSRF never starts setup; failed or interrupted POST cannot claim success", async () => {
  let fetch = mock.method(globalThis, "fetch", async () => ({ ok: true, json: async () => ({ csrf: "bad" }) }));
  await assert.rejects(initializeDeletionJournal());
  assert.equal(fetch.mock.callCount(), 1);
  fetch.mock.restore();
  for (const result of [{ ok: false, status: 409 }, { ok: false, status: 503 }, { ok: true, status: 200 }, null]) {
    fetch = mock.method(globalThis, "fetch", async (url) => {
      if (url === "/api/v1/auth/csrf") return { ok: true, json: async () => ({ csrf: "s".repeat(43) }) };
      if (result === null) throw new Error("synthetic transport error");
      return result;
    });
    await assert.rejects(initializeDeletionJournal());
    assert.equal(fetch.mock.callCount(), 2);
    fetch.mock.restore();
  }
});
