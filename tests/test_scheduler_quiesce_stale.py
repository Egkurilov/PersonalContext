"""Quiescence must not report success while an expired lease is still running."""

import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from personalcontext.jobs.scheduler import Scheduler
from personalcontext.storage.initialize import initialize_database


class StaleQuiescenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_writer_wait_is_bounded(self):
        started, release = threading.Event(), threading.Event()

        def blocked(_connection):
            started.set()
            release.wait(5)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            scheduler = Scheduler(path, {})
            work = asyncio.create_task(scheduler.writer.submit(blocked))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                self.assertFalse(await scheduler.quiesce(timeout=0.1))
            finally:
                release.set()
                await work
                await scheduler.stop()

    async def test_scheduler_timeout_error_is_not_mistaken_for_quiescence_timeout(self):
        async def fail():
            raise TimeoutError("synthetic failure")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            scheduler = Scheduler(path, {})
            scheduler.task = asyncio.create_task(fail())
            try:
                with self.assertRaisesRegex(TimeoutError, "synthetic failure"):
                    await scheduler.quiesce(timeout=2)
            finally:
                scheduler.task = None
                await scheduler.stop()

    async def test_expired_lease_blocks_quiescence_after_handler_returns(self):
        started, release = asyncio.Event(), asyncio.Event()
        clock = [1000.0]

        async def handler(_key):
            started.set()
            await release.wait()

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            scheduler = Scheduler(path, {"synthetic": handler}, poll_interval=0.01)
            try:
                with patch("personalcontext.jobs.repository.time", SimpleNamespace(time=lambda: clock[0])):
                    await scheduler.enqueue("synthetic", "fixture")
                    await scheduler.start()
                    await asyncio.wait_for(started.wait(), 2)
                    clock[0] = 1061.0
                    self.assertFalse(await scheduler.quiesce(timeout=0.1))
                    release.set()
                    self.assertFalse(await scheduler.quiesce(timeout=2))
                    row = await scheduler.writer.submit(lambda c: c.execute(
                        "SELECT status,attempts FROM jobs").fetchone())
                    self.assertEqual(row, ("running", 1))
            finally:
                release.set()
                await scheduler.stop()
