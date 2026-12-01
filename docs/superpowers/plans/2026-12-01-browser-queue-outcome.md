# PC-007 Browser Queue Outcome Plan

**Goal:** Distinguish committed acknowledgements, permanent rejections and unconfirmed delivery before a future queue mutates records.

**Architecture:** A pure function validates the entire response against the issued batch size and produces indices only; any malformed item rejects the entire response. The future queue must atomically match those indices to its original immutable batch, count and clear permanent rejections, retain unconfirmed items, surface conflicts, and repeat consent checks before retry. This component performs none of those actions and does not infer a commit from a transport error.

**Tech stack:** TypeScript and Node's built-in test runner.

1. In `extensions/browser/core/queue/outcome.test.mjs`, supply mixed synthetic `accepted`, `duplicate`, `invalid_event`, `not_permitted`, `not_committed` and `identity_conflict` pairs. Assert their separate index groups.
2. Verify malformed codes, invalid count, mismatched lengths and throwing accessors return `null` for the whole response. Run `node --test extensions/browser/core/queue/outcome.test.mjs`; it must fail before the module exists.
3. Implement `classifyOutcome(value: unknown, count: number)` in `extensions/browser/core/queue/outcome.ts`: accept 1–100 items, require exact `results` and `codes` keys, matching array lengths and supported status/code pairs. Return four index lists or `null` without exposing raw input.
4. Run the node test and `node frontend/node_modules/typescript/bin/tsc --noEmit --strict --target es2022 --module nodenext --moduleResolution nodenext extensions/browser/core/queue/outcome.ts`. Add both commands to `.github/workflows/checks.yml`.
5. Review and commit exact files. Persistent storage, encryption, quotas, TTL, revocation, retries, atomic queue mutation and browser/device testing remain separate acceptance work.
