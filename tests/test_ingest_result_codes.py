"""Synthetic batch responses include useful, non-sensitive per-item codes."""

import sys
import unittest
import uuid
from unittest.mock import patch

import test_ingest_transport_race as fixture

from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestResultCodeTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    post = fixture.IngestTransportRaceTests.post
    prepare_event = fixture.IngestTransportRaceTests.prepare_event

    def test_codes_align_with_order_and_do_not_echo_payload(self):
        device, _source, event = self.prepare_event()
        conflict = event | {"payload": event["payload"] | {"title": "Synthetic conflict"}}
        invalid = event | {"event_id": str(uuid.uuid4()), "source_event_key": "invalid", "kind": "unsupported"}
        denied = event | {"event_id": str(uuid.uuid4()), "source_event_key": "denied",
                          "payload": {"domain": "unapproved.example", "url": "https://unapproved.example/",
                                      "title": "Synthetic private marker"}}
        response = self.post(device, [event, event, conflict, invalid, denied])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"results": ["accepted", "duplicate", "conflict", "rejected", "rejected"],
            "codes": [None, None, "identity_conflict", "invalid_event", "not_permitted"]})
        self.assertNotIn("Synthetic private marker", response.text)
        self.assertNotIn("unapproved.example", response.text)

    def test_pause_race_reports_unknown_commit_outcome_without_acknowledging(self):
        device, _source, event = self.prepare_event()
        latch = self.client.app.state.capture_latch

        async def interleave(*args, **kwargs):
            latch.pause()
            self.assertTrue(latch.drain())
            self.assertTrue(latch.resume_if_unchanged(latch.generation()))
            return await submit_journal_guarded_batch(*args, **kwargs)

        with patch("personalcontext.ingest.transport.http.submit_journal_guarded_batch", side_effect=interleave):
            response = self.post(device, [event])
        self.assertEqual(response.json(), {"results": ["rejected"], "codes": ["not_committed"]})
