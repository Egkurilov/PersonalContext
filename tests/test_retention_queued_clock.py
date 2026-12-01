"""Synthetic scheduled retention rechecks clocks after waiting for the writer."""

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
from personalcontext.ingest.deletion.retention_clock import RetentionClockError
from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionQueuedClockTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def exercise(self, failure):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            wall, mono = [1999], [1000]
            entered, release = threading.Event(), threading.Event()

            def block(_connection):
                entered.set()
                if not release.wait(5):
                    raise RuntimeError("synthetic test timed out")

            with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=lambda: wall[0]),
                  patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: mono[0])):
                self.assertEqual(await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=1999)), 0)
                blocker = asyncio.create_task(self.writer.submit(block))
                self.assertTrue(await asyncio.to_thread(entered.wait, 5))
                wall[0], mono[0] = (2058, 1059) if failure is None else (2059, 1060)
                operation = asyncio.create_task(run_automatic_expiry(self.writer, root=root, latch=self.latch))
                try:
                    for _ in range(200):
                        if self.writer.queue.qsize():
                            break
                        await asyncio.sleep(0.01)
                    self.assertGreater(self.writer.queue.qsize(), 0)
                    wall[0] = 1999 if failure == "rollback" else 2200 if failure == "forward" else 2059
                    mono[0] = 1059 if failure == "monotonic" else 1060 if failure is None else 1061
                finally:
                    release.set()
                await blocker
                if failure is not None:
                    with self.assertRaises(RetentionClockError):
                        await operation
                    self.assertTrue(self.latch.is_paused())
                    self.assertEqual(await self.counts(), (2, 2))
                    self.assertEqual(len(load_store(root)[0]), 0)
                else:
                    self.assertFalse(await operation)
                    self.assertEqual(await self.counts(), (1, 1))
                    value = await self.writer.submit(lambda c: c.execute(
                        "SELECT value FROM app_metadata WHERE key='retention.clock.v1'").fetchone())
                    self.assertEqual(value, ("2059",))

    async def test_observed_rollback_while_queued_never_marks_or_deletes(self):
        await self.exercise("rollback")

    async def test_observed_forward_jump_while_queued_never_marks_or_deletes(self):
        await self.exercise("forward")

    async def test_monotonic_reset_while_queued_never_marks_or_deletes(self):
        await self.exercise("monotonic")

    async def test_normal_queue_delay_uses_fresh_expiry_time(self):
        await self.exercise(None)

    async def test_unavailable_scheduling_clock_pauses_without_writing(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=OSError("synthetic")),
                  self.assertRaises(OSError)):
                await run_automatic_expiry(self.writer, root=root, latch=self.latch)
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(len(load_store(root)[0]), 0)
