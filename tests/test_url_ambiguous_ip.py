"""Browser-numeric hosts must not be mistaken for approved DNS domains."""

import unittest

import test_sanitizer_preview_http as fixture

from personalcontext.privacy.filters.rules import FilterRules, valid_rules
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.privacy.sanitizer.web import sanitize_web
from personalcontext.privacy.url_normalize import normalize_url

AMBIGUOUS = (
    "0x7f.1", "0x7f.0x0.0x0.0x1", "0x7f.0.0.1", "0x7f.1.",
    "0\uff58\uff17\uff46.\uff11", "example.1", "example.0x1", "0x.1",
)


class AmbiguousIpTests(unittest.TestCase):
    def test_ambiguous_numeric_hosts_are_rejected_without_echo(self):
        for index, host in enumerate(AMBIGUOUS):
            with self.subTest(index=index):
                url = "http://" + host + "/synthetic"
                with self.assertRaises(ValueError) as failure:
                    normalize_url(url)
                self.assertEqual(str(failure.exception), "Invalid URL")
                rules = FilterRules(allowed_domains=frozenset({host}))
                self.assertFalse(valid_rules(rules))
                context = SanitizerContext(allowed_domains=frozenset({host}), private=False, sensitivity="ordinary")
                self.assertIsNone(sanitize_web({"url": url}, context))

    def test_canonical_ips_and_unrelated_domains_keep_existing_contract(self):
        self.assertEqual(normalize_url("http://127.0.0.1/synthetic"), "http://127.0.0.1/synthetic")
        self.assertEqual(normalize_url("http://[2001:db8::1]/synthetic"), "http://[2001:db8::1]/synthetic")
        context = SanitizerContext(allowed_domains=frozenset({"0xstuff.example.org"}), private=False, sensitivity="ordinary")
        self.assertIsNotNone(sanitize_web({"url": "https://0xstuff.example.org/article"}, context))


class AmbiguousIpPreviewTests(unittest.TestCase):
    setUp = fixture.SanitizerPreviewHttpTests.setUp
    tearDown = fixture.SanitizerPreviewHttpTests.tearDown

    def test_preview_drops_numeric_host_without_echo(self):
        body = {"kind": "web", "source": "0x7f.1", "data": {"url": "http://0x7f.1/synthetic?marker=1"}}
        response = self.client.post("/api/v1/privacy/preview", json=body, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["result"])
        self.assertNotIn("marker=1", response.text)
        self.assertTrue(self.client.get("/api/v1/privacy/policy").json()["effective_paused"])
