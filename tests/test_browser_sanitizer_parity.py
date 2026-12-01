"""Synthetic browser metadata must agree with the server sanitizer."""

import json
import random
import subprocess
import unittest
from urllib.parse import urlsplit

from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.privacy.sanitizer.web import sanitize_web
from personalcontext.privacy.url_normalize import normalize_url


class BrowserSanitizerParityTests(unittest.TestCase):
    def test_synthetic_unicode_paths_and_metadata(self):
        paths = ["/", "/article", "/статья", "/a/b", "/a/../b", "/%2e%2e/b", "/%252e%252e/b",
                 "/login", "/log%C4%B1n", "/%256cogin", "/%6cogin", "/oauth2", "/article%2f%2fprivate",
                 "/%26amp%3B", "/%2526%2523x6c%253B", "/bad%", "/bad%ff", "/a%0Ab", "/a\\b",
                 "/hello-world", "/%D1%81%D1%82%D0%B0%D1%82%D1%8C%D1%8F", "/%EF%BC%8E%EF%BC%8E/b"]
        titles = [None, "Synthetic title", "Синтетическая статья &amp; обзор", "password=synthetic",
                  "пароль=синтетика", "synthetic@example.org", "123456789", "x" * 32,
                  "Hello &notit; world", "synthetic%40example.org", "<form>", "\u202esynthetic", "🙂 ok"]
        cases = []
        for path in paths:
            for title in titles:
                cases.append({"input": {"url": "https://example.org" + path, "title": title}, "allowed": ["example.org"],
                              "denied": [], "privateState": False, "sensitivity": "ordinary"})
        for host, allowed in [("пример.рф", "xn--e1afmkfd.xn--p1ai"), ("faß.de", "fass.de"),
                              ("xn--fa-hia.de", "xn--fa-hia.de"), ("example.org.", "example.org"),
                              ("mail.example.org", "mail.example.org"), ("0x7f.1", "0x7f.1")]:
            cases.append({"input": {"url": "https://" + host + "/article"}, "allowed": [allowed], "denied": [],
                          "privateState": False, "sensitivity": "ordinary"})
        node = subprocess.run(["node", "tests/support_browser_sanitizer.mjs"], input=json.dumps(cases),
                              capture_output=True, text=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual(node.returncode, 0, node.stderr)
        results = json.loads(node.stdout)
        self.assertEqual(len(results), len(cases))
        for case, actual in zip(cases, results, strict=True):
            with self.subTest(case=case):
                policy = SanitizerContext(frozenset(case["allowed"]), frozenset(case["denied"]),
                                          private=case["privateState"], sensitivity=case["sensitivity"])
                expected = sanitize_web(case["input"], policy)
                value = None if expected is None else {"domain": urlsplit(expected.url).hostname,
                                                        "url": expected.url, "title": expected.title}
                self.assertEqual(actual, value)

    def test_seeded_synthetic_adversarial_corpus(self):
        rng = random.Random(20261201)
        fragments = ["alpha", "login", "logın", "bank", "article", "%6c", "%256c", "%25256c",
                     "%2e", "%252e", "%2f", "%5c", "%00", "%E2%80%AE", "&amp;", "&notit;",
                     "&#x40;", "%26%2333%3B", "ключ", "статья", "ﬁ", "ß", "中", "🙂", "-", "_", "."]
        titles = ["ordinary", "password=synthetic", "пароль&#61;синтетика", "bearer synthetic-token-value",
                  "x" * 32, "100% safe", "Synthetic &amp; text", "hello &#x40; example", "🙂 safe", None]
        cases = []
        for _ in range(1200):
            path = "/" + "/".join("".join(rng.choices(fragments, k=rng.randrange(1, 4))) for _ in range(rng.randrange(1, 4)))
            cases.append({"input": {"url": "https://example.org" + path, "title": rng.choice(titles)},
                          "allowed": ["example.org"], "denied": [], "privateState": False, "sensitivity": "ordinary"})
        node = subprocess.run(["node", "tests/support_browser_sanitizer.mjs"], input=json.dumps(cases),
                              capture_output=True, text=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual(node.returncode, 0, node.stderr)
        results = json.loads(node.stdout)
        self.assertEqual(len(results), len(cases))
        policy = SanitizerContext(frozenset({"example.org"}), private=False, sensitivity="ordinary")
        for case, actual in zip(cases, results, strict=True):
            with self.subTest(case=case):
                expected = sanitize_web(case["input"], policy)
                value = None if expected is None else {"domain": urlsplit(expected.url).hostname,
                                                        "url": expected.url, "title": expected.title}
                self.assertEqual(actual, value)

    def test_synthetic_idna_policy_and_domain_parity(self):
        labels = ["example", "faß", "straße", "σς", "παράδειγμα", "пример", "почта", "банк", "bücher",
                  "İstanbul", "ſignin", "Key", "a\u200cb", "a\u00adb", "a\u200db", "xn--a", "xn--fa-hia",
                  "０x７f", "0x7f", "0127", "a-b", "-bad", "bad-", "a" * 64, "🙂", "mañana"]
        cases = []
        for label in labels:
            for suffix in [".example", ".org", ".0x1", ".123"]:
                host = label + suffix
                try:
                    allowed = [urlsplit(normalize_url("https://" + host + "/")).hostname]
                except ValueError:
                    allowed = []
                cases.append({"input": {"url": "https://" + host + "/article"}, "allowed": allowed,
                              "denied": [], "privateState": False, "sensitivity": "ordinary"})
        node = subprocess.run(["node", "tests/support_browser_sanitizer.mjs"], input=json.dumps(cases),
                              capture_output=True, text=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual(node.returncode, 0, node.stderr)
        results = json.loads(node.stdout)
        self.assertEqual(len(results), len(cases))
        for case, actual in zip(cases, results, strict=True):
            with self.subTest(case=case):
                policy = SanitizerContext(frozenset(case["allowed"]), private=False, sensitivity="ordinary")
                expected = sanitize_web(case["input"], policy)
                value = None if expected is None else {"domain": urlsplit(expected.url).hostname,
                                                        "url": expected.url, "title": expected.title}
                self.assertEqual(actual, value)
