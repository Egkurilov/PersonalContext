"""Trusted-classifier failures fail closed without emitting synthetic input."""

import sys
import unittest

import test_ingest_transport_race as fixture


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestClassifierFailureTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    post = fixture.IngestTransportRaceTests.post
    prepare_event = fixture.IngestTransportRaceTests.prepare_event
    assert_empty = fixture.IngestTransportRaceTests.assert_empty

    def test_failure_pauses_without_echo_or_persistence(self):
        device, _source, event = self.prepare_event()
        app = self.client.app
        def failed(_device, _origin, _body):
            raise RuntimeError("synthetic sensitive marker")
        app.state.ingest_classifier = failed
        response = self.post(device, [event])
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("synthetic sensitive marker", response.text)
        self.assertTrue(app.state.capture_latch.is_paused())
        self.assert_empty()
