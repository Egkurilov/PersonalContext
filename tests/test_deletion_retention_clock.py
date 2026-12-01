"""A retention clock must not go backwards across process restarts."""

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from functools import partial
from pathlib import Path

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.expire_batch import expire_batch
from personalcontext.ingest.deletion.retention_clock import observe_retention_time
from personalcontext.ingest.deletion.store import load_store


class RetentionClockTests(unittest.TestCase):
    def test_high_water_mark_survives_reopen_and_rejects_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clock.db"
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
                connection.commit()
                observe_retention_time(connection, 2000)
                observe_retention_time(connection, 2000)
                observe_retention_time(connection, 2001)
            with closing(sqlite3.connect(path)) as connection:
                with self.assertRaises(ValueError):
                    observe_retention_time(connection, 2000)
                self.assertEqual(connection.execute("SELECT value FROM app_metadata WHERE key='retention.clock.v1'").fetchone(), ("2001",))
                self.assertFalse(connection.in_transaction)

    def test_malformed_watermark_and_non_integer_clock_fail(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            connection.execute("INSERT INTO app_metadata VALUES ('retention.clock.v1','01')")
            connection.commit()
            for now in (1, True, -1, 2**53):
                with self.assertRaises(ValueError):
                    observe_retention_time(connection, now)
                self.assertFalse(connection.in_transaction)
            self.assertEqual(connection.execute("SELECT value FROM app_metadata WHERE key='retention.clock.v1'").fetchone(), ("01",))

    def test_failed_update_rolls_back_without_advancing_watermark(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            observe_retention_time(connection, 20)
            connection.execute("CREATE TRIGGER fail_clock BEFORE UPDATE ON app_metadata "
                               "BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
            connection.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                observe_retention_time(connection, 21)
            self.assertFalse(connection.in_transaction)
            self.assertEqual(connection.execute("SELECT value FROM app_metadata WHERE key='retention.clock.v1'").fetchone(), ("20",))


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ExpiryClockIntegrationTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_rollback_after_empty_pass_pauses_before_any_deletion(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            self.assertEqual(await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=1999)), 0)
            with self.assertRaises(ValueError):
                await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=1998))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((2, 2), 0))
