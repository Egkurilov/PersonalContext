import assert from "node:assert/strict";
import { test } from "node:test";

test("worker accepts only its popup and never returns the bearer", async () => {
  const token = "t".repeat(43), id = "22222222-2222-4222-8222-222222222222";
  let handler, state = {}, calls = 0;
  globalThis.chrome = { runtime: { id: "a".repeat(32), getURL: () => "chrome-extension://test/popup.html",
    onMessage: { addListener: (value) => { handler = value; } } }, storage: { session: {
    setAccessLevel: async () => {}, get: async () => state, set: async (value) => { state = value; }, remove: async () => {},
  } } };
  const original = globalThis.fetch;
  globalThis.fetch = async (url) => { calls++; const body = url.endsWith("/config")
    ? { policy_version: 1, expires_at: 1700000000, paused: true, collection_enabled: false, sources: [] }
    : { device_id: id, token };
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } }); };
  try {
    await import("../../extensions/browser/pairing/background.mjs");
    const request = { action: "enroll", code: "c".repeat(43) };
    assert.equal(handler(request, { id: "other", url: "chrome-extension://test/popup.html" }, () => {}), false);
    assert.equal(handler(request, { id: "a".repeat(32), url: "https://example.test/" }, () => {}), false);
    assert.equal(calls, 0);
    const sender = { id: "a".repeat(32), url: "chrome-extension://test/popup.html" };
    const state = () => new Promise((resolve) => handler({ action: "state" }, sender, resolve));
    assert.deepEqual(await state(), { state: "unpaired" });
    const result = await new Promise((resolve) => {
      assert.equal(handler(request, sender, resolve), true);
    });
    assert.deepEqual(result, { ok: true });
    assert.deepEqual(await state(), { state: "paired" });
    const config = await new Promise((resolve) => handler({ action: "configuration" }, sender, resolve));
    assert.deepEqual(config, { ok: true });
    assert.equal(JSON.stringify(result).includes(token), false);
    assert.equal(JSON.stringify(config).includes(token), false);
    assert.equal(calls, 2);
  } finally { globalThis.fetch = original; delete globalThis.chrome; }
});
