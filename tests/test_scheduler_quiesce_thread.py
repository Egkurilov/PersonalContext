"""Quiescing must not mistake cancellation of to_thread for thread completion."""

import asyncio
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from personalcontext.jobs.scheduler import Scheduler
from personalcontext.storage.initialize import initialize_database


class SchedulerThreadQuiesceTests(unittest.IsolatedAsyncioTestCase):
    async def test_quiesce_waits_for_awaited_thread_to_finish(self):
        started, release, finished = threading.Event(), threading.Event(), threading.Event()

        def work():
            started.set()
            release.wait(5)
            finished.set()

        async def handler(_key):
            await asyncio.to_thread(work)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            scheduler = Scheduler(path, {"synthetic": handler}, poll_interval=0.01)
            try:
                await scheduler.enqueue("synthetic", "fixture")
                await scheduler.start()
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                self.assertFalse(await scheduler.quiesce(timeout=0.1))
                with closing(sqlite3.connect(path)) as connection:
                    self.assertEqual(connection.execute("SELECT status FROM jobs").fetchone(), ("running",))
                self.assertFalse(finished.is_set())
                release.set()
                self.assertTrue(await scheduler.quiesce(timeout=2))
                self.assertTrue(finished.is_set())
            finally:
                release.set()
                await asyncio.to_thread(finished.wait, 2)
                await scheduler.stop()

    async def test_timeout_does_not_claim_work_has_stopped(self):
        started, release, finished = threading.Event(), threading.Event(), threading.Event()

        def work():
            started.set()
            release.wait(5)
            finished.set()

        async def handler(_key):
            await asyncio.to_thread(work)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            scheduler = Scheduler(path, {"synthetic": handler}, poll_interval=0.01)
            try:
                with patch("personalcontext.jobs.scheduler._HANDLER_TIMEOUT", 0.05):
                    await scheduler.enqueue("synthetic", "fixture")
                    await scheduler.start()
                    self.assertTrue(await asyncio.to_thread(started.wait, 2))
                    await asyncio.sleep(0.1)
                    self.assertFalse(await scheduler.quiesce(timeout=0.1))
                    self.assertFalse(finished.is_set())
                    release.set()
                    self.assertTrue(await scheduler.quiesce(timeout=2))
                    with closing(sqlite3.connect(path)) as connection:
                        self.assertEqual(connection.execute("SELECT status FROM jobs").fetchone(), ("pending",))
            finally:
                release.set()
                await asyncio.to_thread(finished.wait, 2)
                await scheduler.stop()
