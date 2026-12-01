import assert from "node:assert/strict";
import { test } from "node:test";

test("a delayed local state cannot overwrite the result of a newer pairing action", async () => {
  const listeners = {}, nodes = Object.fromEntries(["origin", "code", "status", "pair", "heartbeat", "configuration", "disconnect"]
    .map((id) => [id, { textContent: "", value: "", addEventListener: (event, fn) => { listeners[`${id}:${event}`] = fn; } }]));
  const button = { disabled: false };
  let release;
  const pending = new Promise((resolve) => { release = resolve; });
  globalThis.document = { getElementById: (id) => nodes[id], querySelectorAll: () => [button] };
  globalThis.chrome = { runtime: { id: "a".repeat(32), sendMessage: async (message) =>
    message.action === "state" ? pending : { ok: true } } };
  try {
    await import("../../extensions/browser/popup.mjs");
    nodes.code.value = "c".repeat(43);
    listeners["pair:submit"]({ preventDefault() {} });
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(nodes.code.value, "");
    assert.equal(nodes.status.textContent, "Подключено на время сеанса браузера.");
    release({ state: "unpaired" });
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(nodes.status.textContent, "Подключено на время сеанса браузера.");
    assert.equal(button.disabled, false);
  } finally { delete globalThis.document; delete globalThis.chrome; }
});
