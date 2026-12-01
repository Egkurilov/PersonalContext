"""Synthetic clock changes during journal I/O fail closed."""

import asyncio
import os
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
from personalcontext.ingest.deletion.expire_markers import (
    _append_verified_marker,
    _load_locked,
)
from personalcontext.ingest.deletion.retention_clock import RetentionClockError
from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionJournalClockTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_clock_rollback_during_journal_read_leaves_no_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            wall, mono = [1999], [1000]
            entered, release = threading.Event(), threading.Event()

            def delayed(*args, **kwargs):
                result = _load_locked(*args, **kwargs)
                entered.set()
                if not release.wait(5):
                    raise RuntimeError("synthetic test timed out")
                return result

            with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=lambda: wall[0]),
                  patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: mono[0])):
                self.assertEqual(await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=1999)), 0)
                wall[0], mono[0] = 2059, 1060
                with patch("personalcontext.ingest.deletion.expire_markers._load_locked", side_effect=delayed):
                    operation = asyncio.create_task(run_automatic_expiry(self.writer, root=root, latch=self.latch))
                    try:
                        self.assertTrue(await asyncio.to_thread(entered.wait, 3))
                        wall[0], mono[0] = 1999, 1061
                    finally:
                        release.set()
                    with self.assertRaises(RetentionClockError):
                        await operation
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(len(load_store(root)[0]), 0)

    async def test_clock_rollback_between_markers_keeps_recovery_pending(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            await self.writer.submit(lambda c: c.execute("UPDATE events SET expires_at=2000"))
            wall, mono = [1999], [1000]

            def append(*args, **kwargs):
                result = _append_verified_marker(*args, **kwargs)
                wall[0], mono[0] = 1999, 1061
                return result

            with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=lambda: wall[0]),
                  patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: mono[0])):
                self.assertEqual(await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=1999)), 0)
                wall[0], mono[0] = 2059, 1060
                with (patch("personalcontext.ingest.deletion.expire_markers._append_verified_marker", side_effect=append),
                      self.assertRaises(RetentionClockError)):
                    await run_automatic_expiry(self.writer, root=root, latch=self.latch)
            self.assertTrue(self.latch.is_paused())
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(len(load_store(root)[0]), 1)
