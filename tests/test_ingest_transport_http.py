"""Production defaults must refuse synthetic ingestion before any persistence."""

import sqlite3
import unittest
from contextlib import closing

import test_sources_http as fixture
from support_ingest_transport import allow_empty_policy


class IngestTransportDefaultTests(unittest.TestCase):
    setUp = fixture.SourcesHttpTests.setUp
    tearDown = fixture.SourcesHttpTests.tearDown

    def test_classifier_absent_keeps_ingestion_unavailable(self):
        device = self.devices[0]
        headers = {"Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"]}
        response = self.client.post("/api/v1/ingest/batch", content=b'[{"synthetic":"marker"}]',
                                    headers={**headers, "Content-Type": "application/json"})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("marker", response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        with closing(sqlite3.connect(self.client.app.state.scheduler.writer.path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)

    def test_unbound_journal_blocks_classifier_and_pauses(self):
        app, device = self.client.app, self.devices[0]
        called = []
        app.state.ingest_classifier = lambda *_args: called.append(True)
        latch = app.state.capture_latch
        allow_empty_policy(self)
        headers = {"Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"]}
        response = self.client.post("/api/v1/ingest/batch", content=b'[{"synthetic":"marker"}]',
                                    headers={**headers, "Content-Type": "application/json"})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("marker", response.text)
        self.assertEqual(called, [])
        self.assertTrue(latch.is_paused())
