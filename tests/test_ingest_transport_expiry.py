"""Expired consent must block the HTTP path before classification."""

import sys
import time
import unittest
from datetime import UTC, datetime, timedelta
from functools import partial
from unittest.mock import patch

import test_ingest_transport_enabled as fixture
import test_ingest_transport_race as race_fixture


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestTransportExpiryTests(unittest.TestCase):
    setUp = fixture.IngestTransportEnabledTests.setUp
    tearDown = fixture.IngestTransportEnabledTests.tearDown
    enable_synthetic = fixture.IngestTransportEnabledTests.enable_synthetic
    post = fixture.IngestTransportEnabledTests.post
    create = fixture.IngestTransportEnabledTests.create
    prepare_event = race_fixture.IngestTransportRaceTests.prepare_event
    assert_empty = race_fixture.IngestTransportRaceTests.assert_empty

    def test_expired_policy_stops_before_classifier(self):
        self.enable_synthetic()
        app, device = self.client.app, self.devices[0]
        latch = app.state.capture_latch
        self.assertTrue(latch.resume_if_unchanged(latch.generation()))
        now = int(time.time())
        self.client.portal.call(partial(app.state.scheduler.writer.submit,
            lambda c: c.execute("UPDATE capture_policy SET version=2,issued_at=?,expires_at=?,paused=0", (now - 2, now - 1))))
        called = []
        app.state.ingest_classifier = lambda *_args: called.append(True)
        response = self.post(device, [])
        self.assertEqual(response.status_code, 403)
        self.assertEqual(called, [])
        self.assertTrue(latch.is_paused())

    def test_policy_expiring_during_classifier_does_not_commit(self):
        device, _source, event = self.prepare_event()
        now = datetime.now(UTC)
        class Clock:
            calls = 0
            @classmethod
            def now(cls, _zone):
                cls.calls += 1
                return now if cls.calls < 3 else now + timedelta(seconds=601)
        with patch("personalcontext.ingest.transport.prefilter.datetime", Clock):
            response = self.post(device, [event])
        self.assertEqual(response.status_code, 403)
        self.assertTrue(self.client.app.state.capture_latch.is_paused())
        self.assert_empty()
