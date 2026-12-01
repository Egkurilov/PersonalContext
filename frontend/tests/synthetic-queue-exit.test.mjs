import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { test } from "node:test";
import { EXIT_TIMEOUT_MS, waitForCleanExit } from "../../scripts/synthetic_queue_exit.mjs";

const child = () => Object.assign(new EventEmitter(), { exitCode: null, signalCode: null });

test("waits for the actual clean browser exit with a bounded 20-second default", async () => {
  assert.equal(EXIT_TIMEOUT_MS, 20_000);
  const browser = child();
  setTimeout(() => { browser.exitCode = 0; browser.emit("exit", 0, null); }, 20);
  await waitForCleanExit(browser, 500);
  assert.equal(browser.listenerCount("exit"), 0);
});

test("timeout, signal termination and nonzero exit never count as a clean restart", async () => {
  const waiting = child();
  await assert.rejects(waitForCleanExit(waiting, 10));
  assert.equal(waiting.listenerCount("exit"), 0);
  const signaled = child(); signaled.signalCode = "SIGTERM";
  await assert.rejects(waitForCleanExit(signaled, 10));
  const failed = child(); failed.exitCode = 1;
  await assert.rejects(waitForCleanExit(failed, 10));
});
