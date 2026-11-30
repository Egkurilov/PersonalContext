"""Synthetic HTTP ingest preserves duplicate acknowledgements at capacity."""

import sys
import unittest
import uuid
from unittest.mock import patch

import test_ingest_transport_race as fixture


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionCapacityHttpTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    post = fixture.IngestTransportRaceTests.post
    prepare_event = fixture.IngestTransportRaceTests.prepare_event

    def test_capacity_denial_is_not_an_ack_and_retry_remains_duplicate(self):
        device, _source, first = self.prepare_event()
        second = first | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-second"}
        third = first | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-third"}
        with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 2):
            response = self.post(device, [first, second, third, first])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"results": ["accepted", "accepted", "rejected", "duplicate"],
                                           "codes": [None, None, "not_committed", None]})
