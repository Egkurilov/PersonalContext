"""Synthetic browser visit is accepted by the server's structural sanitizer."""

import json
import subprocess
import unittest

from personalcontext.ingest.transport.sanitize_candidate import sanitize_candidate
from personalcontext.ingest.visit.model import WebVisit
from personalcontext.privacy.filters.rules import FilterRules
from personalcontext.privacy.sanitizer.text import sanitize_text


class BrowserSanitizedVisitTests(unittest.TestCase):
    def test_synthetic_queued_visit_passes_server_model_and_filter(self):
        node = subprocess.run(["node", "tests/support_sanitized_visit.mjs"], capture_output=True,
                              text=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual(node.returncode, 0, node.stderr)
        raw = json.loads(node.stdout)
        visit = WebVisit.model_validate(raw)
        self.assertEqual(sanitize_text(visit.source_event_key, 64, allow_multiline=False), visit.source_event_key)
        self.assertEqual(sanitize_candidate(visit, FilterRules(allowed_domains=frozenset({"example.org"}))), raw)
        self.assertEqual(raw["payload"], {"domain": "example.org", "url": "https://example.org/article", "title": "Synthetic & article"})
        self.assertNotIn("discard", node.stdout)
