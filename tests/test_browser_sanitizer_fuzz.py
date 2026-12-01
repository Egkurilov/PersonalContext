"""Seeded synthetic corpus: browser acceptance must not exceed the server's."""

import json
import random
import subprocess
import unittest
from urllib.parse import urlsplit

from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.privacy.sanitizer.web import sanitize_web
from personalcontext.privacy.url_normalize import normalize_url


class BrowserSanitizerCorpusTests(unittest.TestCase):
    def test_seeded_domains_and_titles_have_no_unsafe_acceptance(self):
        rng = random.Random(20261202)
        chars = list("abc银行ßẞςσİıſKéäñøאا中🙂") + ["\u200c", "\u200d", "\u00ad", "\u034f", "\u0301", "\u202e", "\uff0e", "\u3002"]
        fragments = ["alpha", "password", "пароль", "secret", "token", "bearer", "x" * 32, "@", "&#x40;", "%2540",
                     "%26%2364%3B", "%ff", "%", "\u202e", "\ud800", "<form>", "https://", "123456789", "🙂", " "]
        cases = []
        for _ in range(2500):
            host = "".join(rng.choices(chars, k=rng.randrange(1, 6))) + ".org"
            try:
                allowed = [urlsplit(normalize_url("https://" + host + "/")).hostname]
            except ValueError:
                allowed = []
            cases.append({"input": {"url": "https://" + host + "/article"}, "allowed": allowed,
                          "denied": [], "privateState": False, "sensitivity": "ordinary"})
        for _ in range(2000):
            title = "".join(rng.choices(fragments, k=rng.randrange(1, 5)))
            cases.append({"input": {"url": "https://example.org/article", "title": title}, "allowed": ["example.org"],
                          "denied": [], "privateState": False, "sensitivity": "ordinary"})
        node = subprocess.run(["node", "tests/support_browser_sanitizer.mjs"], input=json.dumps(cases),
                              capture_output=True, text=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual(node.returncode, 0, node.stderr)
        results = json.loads(node.stdout)
        self.assertEqual(len(results), len(cases))
        accepted = 0
        for case, actual in zip(cases, results, strict=True):
            if actual is None:
                continue
            accepted += 1
            with self.subTest(case=case):
                policy = SanitizerContext(frozenset(case["allowed"]), private=False, sensitivity="ordinary")
                expected = sanitize_web(case["input"], policy)
                self.assertIsNotNone(expected)
                if expected is not None:
                    self.assertEqual(actual, {"domain": urlsplit(expected.url).hostname, "url": expected.url, "title": expected.title})
        self.assertGreater(accepted, 100)
