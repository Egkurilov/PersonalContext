"""Recheck only canonical, currently allowed synthetic event payloads."""

import json
import unittest

from personalcontext.jobs.event_guard.policy import _payload_allowed
from personalcontext.privacy.sanitizer.rules import SanitizerContext


class EventGuardPolicyTests(unittest.TestCase):
    def test_supported_payloads_and_rejected_changes(self):
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}),
                                   allowed_apps=frozenset({"editor.exe"}), private=False, sensitivity="ordinary")
        web = {"domain": "example.org", "url": "https://example.org/article", "title": "Synthetic"}
        app = {"app": "editor.exe", "title": "Synthetic"}
        for kind, payload in (("web_visit", web), ("web_active", web | {"foreground": True}), ("app_active", app)):
            with self.subTest(kind=kind):
                self.assertTrue(_payload_allowed(kind, json.dumps(payload), context))
        rejected = (("web_visit", web | {"url": "https://example.org/article?secret=x"}),
                    ("web_active", web | {"foreground": False}), ("app_active", app | {"app": "telegram"}),
                    ("web_visit", web | {"unknown": "x"}), ("unknown", web))
        for kind, payload in rejected:
            with self.subTest(kind=kind):
                self.assertFalse(_payload_allowed(kind, json.dumps(payload), context))
