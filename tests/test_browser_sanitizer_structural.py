"""Synthetic URL authority and encoding parity across browser and server."""

import json
import subprocess
import unittest
from urllib.parse import urlsplit

from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.privacy.sanitizer.web import sanitize_web


class BrowserSanitizerStructuralTests(unittest.TestCase):
    def test_synthetic_authority_path_and_port_cases(self):
        authorities = ["example.org", "EXAMPLE.org", "example.org.", "example.org:443", "example.org:80",
                       "example.org:00080", "example.org:0", "example.org:", "example.org:65536",
                       "synthetic:synthetic@example.org", "synthetic@@example.org",
                       "synthetic[bad@example.org", "synthetic]bad@example.org", "synthetic[ok]@example.org",
                       "example.org:1:2", "exa%6dple.org", "example.org:" + "0" * 4301 + "80"]
        paths = ["/article", "/article?synthetic=discard#fragment", "/%252e%252e/private", "/article/%"]
        cases = [{"input": {"url": "https://" + authority + path}, "allowed": ["example.org"], "denied": [],
                  "privateState": False, "sensitivity": "ordinary"} for authority in authorities for path in paths]
        node = subprocess.run(["node", "tests/support_browser_sanitizer.mjs"], input=json.dumps(cases),
                              capture_output=True, text=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual(node.returncode, 0, node.stderr)
        actuals = json.loads(node.stdout)
        self.assertEqual(len(actuals), len(cases))
        policy = SanitizerContext(frozenset({"example.org"}), private=False, sensitivity="ordinary")
        for case, actual in zip(cases, actuals, strict=True):
            with self.subTest(case=case):
                expected = sanitize_web(case["input"], policy)
                value = None if expected is None else {"domain": urlsplit(expected.url).hostname,
                                                        "url": expected.url, "title": expected.title}
                self.assertEqual(actual, value)
