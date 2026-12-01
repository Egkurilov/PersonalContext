"""Synthetic ambiguous hostnames and legacy rules never reach ingestion."""

import sqlite3
import sys
import unittest
import uuid
from contextlib import closing

import test_ingest_transport_race as fixture
from test_url_ambiguous_ip import AMBIGUOUS

from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class NumericHostIngestTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    post = fixture.IngestTransportRaceTests.post
    prepare_event = fixture.IngestTransportRaceTests.prepare_event

    def assert_no_ingestion(self, device, events):
        observed = []
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        self.client.app.state.ingest_classifier = lambda *_args: observed.append(True) or context
        response = self.post(device, events)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"], ["rejected"] * len(events))
        self.assertEqual(observed, [])
        with closing(sqlite3.connect(self.client.app.state.scheduler.writer.path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)

    def test_numeric_hosts_rejected_before_classifier(self):
        device, _source, event = self.prepare_event()
        events = [event | {"event_id": str(uuid.uuid4()), "source_event_key": f"numeric-{index}",
                           "payload": event["payload"] | {"domain": host, "url": "http://" + host + "/synthetic"}}
                  for index, host in enumerate(AMBIGUOUS)]
        self.assert_no_ingestion(device, events)

    def test_legacy_ambiguous_rule_blocks_even_approved_domain(self):
        device, _source, event = self.prepare_event()
        with closing(sqlite3.connect(self.client.app.state.scheduler.writer.path)) as connection:
            connection.execute("INSERT INTO privacy_filter_rules(kind,value) VALUES (?,?)", ("allowed_domains", "0x7f.1"))
            connection.commit()
        self.assert_no_ingestion(device, [event])
