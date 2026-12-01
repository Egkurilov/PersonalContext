"""Synthetic point-event timing survives HTTP ingestion and SQLite reopening."""

import sqlite3
import sys
import unittest
import uuid
from contextlib import closing

import test_ingest_transport_race as fixture


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestTemporalPersistenceTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    prepare_event = fixture.IngestTransportRaceTests.prepare_event
    post = fixture.IngestTransportRaceTests.post

    def test_timezone_and_unknown_duration_persist_and_invalid_time_does_not(self):
        device, _source, sample = self.prepare_event()
        point = sample | {"timezone": "America/New_York", "ended_at": None, "duration_ms": None}
        response = self.post(device, [point])
        self.assertEqual(response.json(), {"results": ["accepted"], "codes": [None]})
        self.assertEqual(self.post(device, [point]).json(), {"results": ["duplicate"], "codes": [None]})
        invalid_base = point | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-invalid"}
        for invalid in (invalid_base | {"started_at": "2026-03-08T01:30:00-05:00"},
                        invalid_base | {"timezone": "Invalid/Synthetic"}, invalid_base | {"duration_ms": 1}):
            with self.subTest(case=invalid):
                response = self.post(device, [invalid])
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["results"], ["rejected"])
                self.assertNotIn("2026-03-08", response.text)
                self.assertNotIn("Invalid/Synthetic", response.text)
        path = self.client.app.state.scheduler.writer.path
        for _ in range(2):
            with closing(sqlite3.connect(path)) as connection:
                row = connection.execute(
                    "SELECT started_at,observed_at,timezone,granularity,ended_at,duration_ms,job_key "
                    "FROM events WHERE event_id=?", (point["event_id"],),
                ).fetchone()
                self.assertEqual(row, (point["started_at"], point["observed_at"], "America/New_York",
                                       "point", None, None, "event:" + point["event_id"]))
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs WHERE idempotency_key=?",
                                                    (row[-1],)).fetchone()[0], 1)
