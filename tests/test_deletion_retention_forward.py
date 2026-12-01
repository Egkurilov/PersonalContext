"""Wall-clock jumps must not cause early deletion of synthetic events."""

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.expire_batch import expire_batch
from personalcontext.ingest.deletion.retention_clock import observe_retention_time
from personalcontext.ingest.deletion.store import load_store

MONO = "personalcontext.ingest.deletion.retention_clock._monotonic_seconds"


class ForwardClockTests(unittest.TestCase):
    def test_forward_jump_is_rejected_after_database_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clock.db"
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
                with patch(MONO, return_value=1000, create=True):
                    observe_retention_time(connection, 2000)
            with closing(sqlite3.connect(path)) as connection, patch(MONO, return_value=1001, create=True):
                with self.assertRaises(ValueError):
                    observe_retention_time(connection, 3000)
                self.assertEqual(connection.execute("SELECT value FROM app_metadata WHERE key='retention.clock.v1'").fetchone(), ("2000",))
                self.assertFalse(connection.in_transaction)

    def test_small_repeated_jumps_cannot_accumulate(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            with patch(MONO, side_effect=[1000, 1001, 1002], create=True):
                observe_retention_time(connection, 2000)
                observe_retention_time(connection, 2004)
                with self.assertRaises(ValueError):
                    observe_retention_time(connection, 2008)

    def test_monotonic_reset_and_incomplete_anchor_are_rejected(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            with patch(MONO, return_value=1000, create=True):
                observe_retention_time(connection, 2000)
            with patch(MONO, return_value=999, create=True), self.assertRaises(ValueError):
                observe_retention_time(connection, 2001)
            connection.execute("DELETE FROM app_metadata WHERE key='retention.anchor.monotonic.v1'")
            connection.commit()
            with patch(MONO, return_value=1002, create=True), self.assertRaises(ValueError):
                observe_retention_time(connection, 2002)

    def test_rollback_above_original_anchor_is_rejected(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            with patch(MONO, side_effect=[1000, 1010, 1009]):
                observe_retention_time(connection, 2000)
                observe_retention_time(connection, 2010)
                with self.assertRaises(ValueError):
                    observe_retention_time(connection, 2010)

    def test_legacy_watermark_requires_a_nearby_first_sample(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            connection.execute("INSERT INTO app_metadata VALUES ('retention.clock.v1','2000')")
            connection.commit()
            with patch(MONO, return_value=1000), self.assertRaises(ValueError):
                observe_retention_time(connection, 2100)
            with patch(MONO, return_value=1000):
                observe_retention_time(connection, 2002)

    def test_last_monotonic_write_failure_rolls_back_wall_mark(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            with patch(MONO, return_value=1000):
                observe_retention_time(connection, 2000)
            connection.execute("CREATE TRIGGER fail_monotonic BEFORE UPDATE ON app_metadata "
                               "WHEN OLD.key='retention.monotonic.v1' BEGIN SELECT RAISE(ABORT,'synthetic'); END")
            connection.commit()
            with patch(MONO, return_value=1001), self.assertRaises(sqlite3.IntegrityError):
                observe_retention_time(connection, 2001)
            values = dict(connection.execute("SELECT key,value FROM app_metadata"))
            self.assertEqual(values["retention.clock.v1"], "2000")
            self.assertEqual(values["retention.monotonic.v1"], "1000")
            self.assertFalse(connection.in_transaction)


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ForwardExpiryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_forward_jump_pauses_before_markers_or_deletion(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            with patch(MONO, side_effect=[1000, 1001], create=True):
                self.assertEqual(await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=1999)), 0)
                with self.assertRaises(ValueError):
                    await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=2100))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((2, 2), 0))
