"""Marker reuse must preserve both identities and content/event scope."""

import unittest
import uuid

from personalcontext.ingest.deletion.content_marker import content_marker
from personalcontext.ingest.deletion.coverage import MarkerCoverage
from personalcontext.ingest.deletion.marker import deletion_marker


class MarkerCoverageTests(unittest.TestCase):
    def test_partial_identity_coverage_must_not_suppress_new_marker(self):
        key, event, other, source = b"x" * 32, str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        target = deletion_marker(key, event, source, "synthetic-key")
        event_only = deletion_marker(key, event, source, "different-key")
        source_only = deletion_marker(key, other, source, "synthetic-key")
        self.assertFalse(MarkerCoverage([event_only]).covers(target))
        self.assertFalse(MarkerCoverage([source_only]).covers(target))
        self.assertTrue(MarkerCoverage([event_only, source_only]).covers(target))

    def test_full_marker_covers_content_but_content_does_not_cover_event(self):
        key, event, source = b"x" * 32, str(uuid.uuid4()), str(uuid.uuid4())
        full = deletion_marker(key, event, source, "synthetic-key")
        content = content_marker(key, event, source, "synthetic-key")
        self.assertTrue(MarkerCoverage([full]).covers(content, full))
        self.assertFalse(MarkerCoverage([content]).covers(full))
        self.assertTrue(MarkerCoverage([content]).covers(content, full))
