import assert from "node:assert/strict";
import { test } from "node:test";
import { classifyOutcome } from "./outcome.ts";

test("distinguishes confirmed, permanent, unknown and conflicting outcomes", () => {
  const response = { results: ["accepted", "duplicate", "rejected", "rejected", "rejected", "conflict"],
    codes: [null, null, "invalid_event", "not_permitted", "not_committed", "identity_conflict"] };
  assert.deepEqual(classifyOutcome(response, 6), {
    confirmed: [0, 1], permanent: [2, 3], unconfirmed: [4], conflicts: [5],
  });
});

test("any malformed or mismatched response fails as a whole", () => {
  const valid = { results: ["accepted"], codes: [null] };
  for (const [response, count] of [[valid, 0], [valid, 2], [valid, 101], [valid, 1.5],
    [{ ...valid, extra: true }, 1], [{ results: ["accepted"], codes: ["invalid_event"] }, 1],
    [{ results: ["rejected"], codes: [null] }, 1], [{ results: ["rejected"], codes: ["unknown"] }, 1],
    [{ results: ["conflict"], codes: ["not_committed"] }, 1], [null, 1],
    [{ results: ["accepted", "duplicate"], codes: [null] }, 2]]) {
    assert.equal(classifyOutcome(response, count), null);
  }
});

test("a malformed item prevents all actions even after valid items", () => {
  assert.equal(classifyOutcome({ results: ["accepted", "duplicate"], codes: [null, "invalid_event"] }, 2), null);
  assert.equal(classifyOutcome({ get results() { throw new Error("synthetic"); }, codes: [] }, 1), null);
});
