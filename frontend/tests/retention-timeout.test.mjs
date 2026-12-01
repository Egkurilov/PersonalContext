import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { initializeDeletionJournal, readJournalEligibility, readRetentionStatus } from "../src/retentionStatusApi.ts";

afterEach(() => mock.restoreAll());

test("stalled status reads end at the deadline and do not accumulate", async () => {
  for (const read of [readRetentionStatus, readJournalEligibility]) {
    const controller = new AbortController();
    mock.method(AbortSignal, "timeout", () => controller.signal);
    let release;
    const fetch = mock.method(globalThis, "fetch", () => new Promise(resolve => { release = resolve; }));
    const pending = read();
    await new Promise(resolve => setImmediate(resolve));
    controller.abort();
    await assert.rejects(pending);
    await assert.rejects(read());
    assert.equal(fetch.mock.callCount(), 1);
    release({ ok: false });
    await new Promise(resolve => setImmediate(resolve));
    mock.restoreAll();
  }
});

test("late CSRF cannot start journal setup; pending request blocks another attempt", async () => {
  const controller = new AbortController();
  mock.method(AbortSignal, "timeout", () => controller.signal);
  let release;
  const fetch = mock.method(globalThis, "fetch", () => new Promise(resolve => { release = resolve; }));
  const pending = initializeDeletionJournal();
  await new Promise(resolve => setImmediate(resolve));
  controller.abort();
  await assert.rejects(pending);
  await assert.rejects(initializeDeletionJournal());
  assert.equal(fetch.mock.callCount(), 1);
  release({ ok: true, json: async () => ({ csrf: "s".repeat(43) }) });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(fetch.mock.callCount(), 1);
});

test("timed-out journal POST is unconfirmed and cannot overlap", async () => {
  const controller = new AbortController();
  mock.method(AbortSignal, "timeout", () => controller.signal);
  let release;
  const fetch = mock.method(globalThis, "fetch", async url => url === "/api/v1/auth/csrf"
    ? { ok: true, json: async () => ({ csrf: "s".repeat(43) }) }
    : new Promise(resolve => { release = resolve; }));
  const pending = initializeDeletionJournal();
  await new Promise(resolve => setImmediate(resolve));
  controller.abort();
  await assert.rejects(pending);
  await assert.rejects(initializeDeletionJournal());
  assert.equal(fetch.mock.callCount(), 2);
  release({ ok: true, status: 204 });
  await new Promise(resolve => setImmediate(resolve));
});

test("a delayed CSRF body cannot start setup and the slot is released on settlement", async () => {
  const controller = new AbortController();
  mock.method(AbortSignal, "timeout", () => controller.signal);
  let release;
  const fetch = mock.method(globalThis, "fetch", async () => ({ ok: true,
    json: () => new Promise(resolve => { release = resolve; }) }));
  const pending = initializeDeletionJournal();
  await new Promise(resolve => setImmediate(resolve));
  controller.abort();
  await assert.rejects(pending);
  release({ csrf: "s".repeat(43) });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(fetch.mock.callCount(), 1);
  mock.restoreAll();
  const retry = mock.method(globalThis, "fetch", async url => url === "/api/v1/auth/csrf"
    ? { ok: true, json: async () => ({ csrf: "s".repeat(43) }) } : { ok: true, status: 204 });
  await initializeDeletionJournal();
  assert.equal(retry.mock.callCount(), 2);
});
