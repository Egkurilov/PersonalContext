"""Automatic expiry uses a protected journal and synthetic data only."""

import os
import sqlite3
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.automatic import automatic_expiry
from personalcontext.ingest.deletion.store import load_store
from personalcontext.privacy.runtime.latch import CaptureLatch

MONO = "personalcontext.ingest.deletion.retention_clock._monotonic_seconds"


class UnboundRetentionTests(unittest.TestCase):
    def test_unbound_legacy_events_remain_untouched(self):
        with sqlite3.connect(":memory:") as connection:
            connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            connection.execute("CREATE TABLE events(event_id TEXT NOT NULL)")
            connection.execute("INSERT INTO events VALUES ('synthetic')")
            connection.commit()
            self.assertEqual(automatic_expiry(connection, root=Path("unused"), latch=CaptureLatch(), now=2000), 0)
            self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone(), (1,))
            self.assertEqual(connection.execute("SELECT count(*) FROM app_metadata").fetchone(), (0,))


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class AutomaticExpiryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def run_pass(self, root, now):
        return await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=now))

    async def test_waits_for_mature_clock_before_bounded_expiry(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            with patch(MONO, side_effect=[1000, 1001, 1060, 1060]):
                self.assertEqual(await self.run_pass(root, 1999), 0)
                self.assertEqual(await self.run_pass(root, 2000), 0)
                self.assertEqual(await self.counts(), (2, 2))
                self.assertEqual(await self.run_pass(root, 2059), 1)
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((1, 1), 1))
            self.assertTrue(self.latch.is_paused())

    async def test_running_job_defers_expiry_until_it_is_finished(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            await self.writer.submit(lambda c: c.execute("UPDATE jobs SET status='running'"))
            with patch(MONO, side_effect=[1000, 1060, 1061, 1061]):
                self.assertEqual(await self.run_pass(root, 1999), 0)
                self.assertEqual(await self.run_pass(root, 2059), 0)
                self.assertEqual((await self.counts(), len(load_store(root)[0])), ((2, 2), 0))
                await self.writer.submit(lambda c: c.execute("UPDATE jobs SET status='pending'"))
                self.assertEqual(await self.run_pass(root, 2060), 1)

    async def test_clock_jump_pauses_without_removing_events(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            with patch(MONO, side_effect=[1000, 1001]):
                self.assertEqual(await self.run_pass(root, 1999), 0)
                with self.assertRaises(ValueError):
                    await self.run_pass(root, 2100)
            self.assertTrue(self.latch.is_paused())
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((2, 2), 0))

    async def test_missing_journal_stops_before_any_event_is_deleted(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            (root / "journal.bin").unlink()
            with patch(MONO, side_effect=[1000, 1060, 1060]):
                self.assertEqual(await self.run_pass(root, 1999), 0)
                with self.assertRaises((ValueError, OSError)):
                    await self.run_pass(root, 2059)
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (2, 2))

    async def test_unbound_empty_profile_does_not_initialize_clock(self):
        root = Path(self.path).parent / "absent-journal"
        self.assertEqual(await self.run_pass(root, 2000), 0)
        rows = await self.writer.submit(lambda c: c.execute(
            "SELECT count(*) FROM app_metadata WHERE key LIKE 'retention.%'").fetchone()[0])
        self.assertEqual(rows, 0)
