import assert from "node:assert/strict";
import { test } from "node:test";
import { IngestError } from "../src/ingestClientError.ts";
import { retryDelay } from "../src/ingestRetryDelay.ts";

const failure = (hint = { kind: "none" }) => new IngestError("retryable", "unknown", 503, hint);

test("equal jitter grows exponentially and is bounded", () => {
  assert.equal(retryDelay(failure(), 1, 120000, 100000, 0), 500);
  assert.equal(retryDelay(failure(), 2, 120000, 100000, 0), 1000);
  assert.equal(retryDelay(failure(), 3, 120000, 100000, 0.5), 3000);
  assert.equal(retryDelay(failure(), 4, 120000, 100000, 0.999), 7996);
});

test("server delay is a floor and never shortened to fit the budget", () => {
  assert.equal(retryDelay(failure({ kind: "delay", seconds: 2 }), 1, 5000, 100000, 0), 2000);
  assert.equal(retryDelay(failure({ kind: "date", atMs: 102500 }), 1, 5000, 100000, 0), 2500);
  assert.equal(retryDelay(failure({ kind: "date", atMs: 100000 }), 1, 5000, 100000, 0), 500);
  assert.equal(retryDelay(failure({ kind: "delay", seconds: 10 }), 1, 5000, 100000, 0), null);
  assert.equal(retryDelay(failure({ kind: "invalid" }), 1, 5000, 100000, 0), null);
  assert.equal(retryDelay(failure({ kind: "delay", seconds: Number.MAX_SAFE_INTEGER }), 1, 5000, 100000, 0), null);
});

test("invalid clocks, randomness, non-retryable errors and exhausted budgets deny", () => {
  for (const random of [-1, 1, NaN]) assert.equal(retryDelay(failure(), 1, 5000, 100000, random), null);
  assert.equal(retryDelay(failure(), 0, 5000, 100000, 0), null);
  assert.equal(retryDelay(failure(), 1, 500, 100000, 0), null);
  assert.equal(retryDelay(failure(), 1, 5000, NaN, 0), null);
  assert.equal(retryDelay(new IngestError("action_required", "unknown", 403), 1, 5000, 100000, 0), null);
});
