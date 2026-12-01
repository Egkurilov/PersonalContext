"""Synthetic SQLite lock delays cannot authorize stale-time retention."""

import asyncio
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.automatic import (
    automatic_expiry,
    run_automatic_expiry,
)
from personalcontext.ingest.deletion.retention_clock import (
    RetentionClockError,
    observe_retention_time,
)
from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionLockedClockTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_clock_rollback_while_waiting_for_sqlite_never_marks_or_deletes(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            wall, mono = [1999], [1000]
            entered = threading.Event()
            with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=lambda: wall[0]),
                  patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: mono[0])):
                self.assertEqual(await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=1999)), 0)
                lock = sqlite3.connect(self.path, isolation_level=None)
                lock.execute("BEGIN IMMEDIATE")

                def observe(*args, **kwargs):
                    entered.set()
                    return observe_retention_time(*args, **kwargs)

                try:
                    wall[0], mono[0] = 2059, 1060
                    with patch("personalcontext.ingest.deletion.automatic.observe_retention_time", side_effect=observe):
                        operation = asyncio.create_task(run_automatic_expiry(self.writer, root=root, latch=self.latch))
                        try:
                            self.assertTrue(await asyncio.to_thread(entered.wait, 3))
                            wall[0], mono[0] = 1999, 1061
                        finally:
                            lock.rollback()
                        with self.assertRaises(RetentionClockError):
                            await operation
                finally:
                    lock.close()
                self.assertTrue(self.latch.is_paused())
                self.assertEqual(await self.counts(), (2, 2))
                self.assertEqual(len(load_store(root)[0]), 0)
