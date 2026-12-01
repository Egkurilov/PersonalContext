"""An owner may replace legacy ambiguous host rules without enabling capture."""

import sqlite3
import unittest
from contextlib import closing
from datetime import UTC, datetime
from functools import partial

import test_device_http as fixture

from personalcontext.privacy.capture_policy import CaptureRequest
from personalcontext.privacy.filters.legacy_numeric import _legacy_numeric_domain
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.privacy.sanitizer.transaction import prepare_web


class LegacyNumericRecognitionTests(unittest.TestCase):
    def test_only_formerly_valid_canonical_dns_shapes_are_recognized(self):
        for value in ("0x7f.1", "example.0x1", "example.1", "0x.1"):
            self.assertTrue(_legacy_numeric_domain(value))
        for value in ("127.1", "example..1", "EXAMPLE.1", "example.1.", "example.org", "synthetic/1"):
            self.assertFalse(_legacy_numeric_domain(value))


class LegacyAmbiguousFilterTests(unittest.TestCase):
    setUp = fixture.DeviceHttpTests.setUp
    tearDown = fixture.DeviceHttpTests.tearDown

    def test_owner_can_replace_legacy_ambiguous_rules_only_while_paused(self):
        with closing(sqlite3.connect(self.path)) as connection:
            connection.executemany("INSERT INTO privacy_filter_rules(kind,value) VALUES (?,?)", [
                ("allowed_domains", "example.org"), ("allowed_domains", "0x7f.1"),
                ("denied_domains", "example.0x1")])
            connection.commit()
        current = self.client.get("/api/v1/privacy/filters")
        self.assertEqual(current.status_code, 200)
        self.assertIn("0x7f.1", current.json()["allowed_domains"])
        owner = {**self.headers, "X-CSRF-Token": self.csrf}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=current.json(), headers=owner).status_code, 400)
        policy = {"version": 1, "paused": False, "ttl": 600, "allowed": ["synthetic-source"], "denied": [],
                  "grants": [{"source": "synthetic-source", "scope": "metadata"}]}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=owner).status_code, 200)
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        request = CaptureRequest("synthetic-source", "metadata", 2, False, "ordinary")
        result = self.client.portal.call(self.client.app.state.scheduler.writer.submit,
            partial(prepare_web, request=request, context=context, value={"url": "https://example.org/article"},
                    latch=self.client.app.state.capture_latch, clock=lambda: datetime.now(UTC)))
        self.assertIsNone(result)
        rules = {"version": 2, "allowed_domains": ["example.org"], "denied_domains": [],
                 "allowed_apps": [], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=rules, headers=self.headers).status_code, 403)
        response = self.client.patch("/api/v1/privacy/filters", json=rules, headers=owner)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"version": 3, "paused": True})
        self.assertTrue(self.client.get("/api/v1/privacy/policy").json()["effective_paused"])
        self.assertNotIn("0x7f.1", self.client.get("/api/v1/audit").text)

    def test_unrelated_corruption_remains_unavailable(self):
        with closing(sqlite3.connect(self.path)) as connection:
            connection.executemany("INSERT INTO privacy_filter_rules(kind,value) VALUES (?,?)", [
                ("allowed_domains", "0x7f.1"), ("denied_apps", "C:\\synthetic.exe")])
            connection.commit()
        self.assertEqual(self.client.get("/api/v1/privacy/filters").status_code, 503)
        owner = {**self.headers, "X-CSRF-Token": self.csrf}
        rules = {"version": 1, "allowed_domains": [], "denied_domains": [], "allowed_apps": [], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=rules, headers=owner).status_code, 503)
        self.assertTrue(self.client.app.state.capture_latch.is_paused())
