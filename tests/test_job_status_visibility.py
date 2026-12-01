"""Read-time status filtering rejects unsupported or malformed stored metadata."""

import json
import unittest

from personalcontext.jobs.status_visibility import Visibility
from personalcontext.privacy.sanitizer.rules import SanitizerContext


class JobStatusVisibilityTests(unittest.TestCase):
    def test_invalid_kind_source_and_payload_fail_closed(self):
        rules = Visibility(frozenset({"denied"}), SanitizerContext(
            allowed_domains=frozenset({"example.org"}), allowed_apps=frozenset({"reader.exe"}),
            private=False, sensitivity="ordinary"))
        payload = json.dumps({"domain": "example.org", "url": "https://example.org/article", "title": "Synthetic"})
        self.assertTrue(rules.allows("allowed", "web_visit", "browser", payload))
        self.assertFalse(rules.allows("denied", "web_visit", "browser", payload))
        self.assertFalse(rules.allows("allowed", "web_visit", "windows", payload))
        self.assertFalse(rules.allows("allowed", "unknown", "browser", payload))
        self.assertFalse(rules.allows("allowed", "web_visit", "browser", "{synthetic"))
        self.assertFalse(rules.allows("allowed", "web_visit", "browser", json.dumps({"url": "synthetic"})))
        self.assertFalse(rules.allows("allowed", "idle", "windows", "{}"))
        self.assertFalse(rules.allows("allowed", "lock", "windows", "{}"))
        self.assertFalse(rules.allows("allowed", "idle", "windows", '{"title":"synthetic"}'))
