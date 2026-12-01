"""Shutdown keeps a running lease when a handler resists cancellation."""

import asyncio
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from personalcontext.jobs.scheduler import Scheduler
from personalcontext.storage.initialize import initialize_database


class SchedulerResistantStopTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_is_bounded_and_does_not_release_active_lease(self):
        started, cancelled, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def handler(_key):
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                await release.wait()

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            scheduler = Scheduler(path, {"synthetic": handler}, poll_interval=0.01)
            try:
                with (patch("personalcontext.jobs.scheduler._HANDLER_TIMEOUT", 0.05),
                      patch("personalcontext.jobs.scheduler._STOP_TIMEOUT", 0.1),
                      patch("personalcontext.jobs.scheduler._CANCEL_DRAIN_TIMEOUT", 0.1)):
                    await scheduler.enqueue("synthetic", "fixture")
                    await scheduler.start()
                    await asyncio.wait_for(started.wait(), 2)
                    await asyncio.sleep(0.1)
                    await asyncio.wait_for(scheduler.stop(), 1)
                    self.assertTrue(cancelled.is_set())
                    with closing(sqlite3.connect(path)) as connection:
                        self.assertEqual(connection.execute("SELECT status FROM jobs").fetchone(), ("running",))
            finally:
                release.set()
                if scheduler._active is not None:
                    await asyncio.wait({scheduler._active}, timeout=2)
                if not scheduler.writer.closed:
                    await scheduler.stop()
