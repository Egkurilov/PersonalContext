"""Synthetic ingestion commits event and outbox together with WAL readers active."""

import sqlite3
import sys
import unittest
from contextlib import ExitStack, closing

import test_ingest_transport_race as fixture


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestWalReadersTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    post = fixture.IngestTransportRaceTests.post
    prepare_event = fixture.IngestTransportRaceTests.prepare_event

    @staticmethod
    def counts(connection):
        return tuple(connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                     for table in ("events", "jobs"))

    def test_two_snapshots_do_not_block_atomic_event_and_outbox_commit(self):
        device, _source, event = self.prepare_event()
        path = self.client.app.state.scheduler.writer.path
        with ExitStack() as stack:
            readers = [stack.enter_context(closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True))) for _ in range(2)]
            for reader in readers:
                self.assertEqual(reader.execute("PRAGMA journal_mode").fetchone(), ("wal",))
                reader.execute("BEGIN")
                self.assertEqual(self.counts(reader), (0, 0))
            response = self.post(device, [event])
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"results": ["accepted"], "codes": [None]})
            for reader in readers:
                self.assertEqual(self.counts(reader), (0, 0))
                reader.rollback()
                self.assertEqual(self.counts(reader), (1, 1))
                self.assertEqual(reader.execute("SELECT count(*) FROM events e JOIN jobs j "
                                               "ON j.idempotency_key=e.job_key").fetchone(), (1,))
