import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { sanitizeWeb } from "../src/browserSanitizer/web.ts";

const fixtures = JSON.parse(await readFile(new URL("../../tests/fixtures/sanitizer-web.json", import.meta.url), "utf8"));
const context = (extra = {}) => ({ allowedDomains: ["example.org"], deniedDomains: [], private: false, sensitivity: "ordinary", ...extra });

test("matches shared synthetic web sanitizer contract", () => {
  for (const fixture of fixtures) {
    const policy = context({ allowedDomains: ["example.org", ...(fixture.domain ? [fixture.domain] : [])],
      private: "private" in fixture ? fixture.private : false });
    assert.equal(sanitizeWeb({ url: fixture.url }, policy)?.url ?? null, fixture.expected, fixture.case);
  }
});

test("removes userinfo, query and fragment while preserving ordinary Unicode metadata", () => {
  const credentials = ["synthetic-user", "synthetic-pass"].join(":") + "@";
  const result = sanitizeWeb({ url: `https://${credentials}example.org/статья?secret=synthetic#fragment`,
    title: "Синтетическая статья &amp; обзор" }, context());
  assert.deepEqual(result, { domain: "example.org", url: "https://example.org/%D1%81%D1%82%D0%B0%D1%82%D1%8C%D1%8F",
    title: "Синтетическая статья & обзор" });
});

test("rejects unsafe input and unknown trust without echoing any source value", () => {
  for (const input of [
    { url: "https://example.org/login" }, { url: "https://example.org/%256cogin" },
    { url: "https://example.org/%2e%2e/article" }, { url: "https://example.org/a%2fb%2fc%2f%2f" },
    { url: "https://example.org/article", title: "password=synthetic" },
    { url: "https://example.org/article", title: "synthetic@example.org" },
    { url: "https://example.org/article", title: "synthetic", extra: "synthetic" },
  ]) assert.equal(sanitizeWeb(input, context()), null);
  for (const changes of [{ private: true }, { private: null }, { sensitivity: "unknown" },
    { allowedDomains: [] }, { deniedDomains: ["example.org"] }]) {
    assert.equal(sanitizeWeb({ url: "https://example.org/article" }, context(changes)), null);
  }
});

test("malformed sparse or spoofed filter arrays cannot authorize a domain", () => {
  const sparse = Array(1), allowed = ["example.org"], denied = Array(1);
  assert.equal(sanitizeWeb({ url: "https://example.org/article" }, context({ allowedDomains: [...allowed, ...sparse] })), null);
  assert.equal(sanitizeWeb({ url: "https://example.org/article" }, context({ deniedDomains: denied })), null);
  const spoofed = ["bad domain"];
  spoofed.every = () => true;
  spoofed.includes = () => true;
  assert.equal(sanitizeWeb({ url: "https://example.org/article" }, context({ allowedDomains: spoofed })), null);
  let lengthReads = 0;
  const once = new Proxy(["example.org"], { get(target, key, receiver) {
    if (key === "length" && ++lengthReads > 1) throw new Error("must snapshot length once");
    return Reflect.get(target, key, receiver);
  } });
  assert.equal(sanitizeWeb({ url: "https://example.org/article" }, context({ allowedDomains: once }))?.domain, "example.org");
  assert.equal(lengthReads, 1);
});

test("denied domain or sensitive path is rejected before reading the title", () => {
  for (const url of ["https://unknown.example/article", "https://example.org/login"]) {
    let reads = 0;
    const input = { url, get title() { reads++; return "synthetic"; } };
    assert.equal(sanitizeWeb(input, context()), null);
    assert.equal(reads, 0);
  }
});

test("empty or invalid owner filters reject before reading a URL", () => {
  for (const changes of [{ allowedDomains: [] }, { deniedDomains: Array(1) }, { allowedDomains: ["bad domain"] }]) {
    let reads = 0;
    const input = { get url() { reads++; return "https://example.org/article"; } };
    assert.equal(sanitizeWeb(input, context(changes)), null);
    assert.equal(reads, 0);
  }
});
