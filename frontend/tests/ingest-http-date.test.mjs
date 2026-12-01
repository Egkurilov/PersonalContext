import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { ingestResponseError } from "../src/ingestClientError.ts";

const hint = (value) => ingestResponseError(new Response(null, {
  status: 503, headers: { "Retry-After": value },
})).retryAfter;
afterEach(() => mock.restoreAll());

test("accepts all HTTP-date forms and validates calendar and weekday", () => {
  for (const value of ["Sun, 06 Nov 1994 08:49:37 GMT", "Sunday, 06-Nov-94 08:49:37 GMT",
    "Sun Nov  6 08:49:37 1994"]) {
    assert.deepEqual(hint(value), { kind: "date", atMs: Date.UTC(1994, 10, 6, 8, 49, 37) });
  }
  for (const value of ["Mon, 06 Nov 1994 08:49:37 GMT", "Sun, 31 Feb 1994 08:49:37 GMT",
    "Sunday, 06-Nov-94 25:00:00 GMT", "Sun Nov  6 08:49:37 1994 extra"]) {
    assert.deepEqual(hint(value), { kind: "invalid" });
  }
});

test("two-digit years more than 50 years ahead refer to the prior century", () => {
  mock.method(Date, "now", () => Date.UTC(2026, 0, 1));
  assert.deepEqual(hint("Saturday, 01-Jan-77 00:00:00 GMT"), { kind: "date", atMs: Date.UTC(1977, 0, 1) });
  assert.deepEqual(hint("Thursday, 01-Jan-26 00:00:00 GMT"), { kind: "date", atMs: Date.UTC(2026, 0, 1) });
  assert.deepEqual(hint("Wednesday, 01-Jan-76 00:00:00 GMT"), { kind: "date", atMs: Date.UTC(2076, 0, 1) });
  assert.deepEqual(hint("Friday, 02-Jan-76 00:00:00 GMT"), { kind: "date", atMs: Date.UTC(1976, 0, 2) });
  assert.deepEqual(hint("Thursday, 01-Jan-76 00:00:01 GMT"), { kind: "date", atMs: Date.UTC(1976, 0, 1, 0, 0, 1) });
});

test("leap-second representation never results in an earlier wait", () => {
  assert.deepEqual(hint("Sat, 31 Dec 2016 23:59:60 GMT"), { kind: "date", atMs: Date.UTC(2017, 0, 1) });
});
