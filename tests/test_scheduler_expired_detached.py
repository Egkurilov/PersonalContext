"""An expired lease cannot prove that detached work stopped with its handler."""

import asyncio
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from personalcontext.jobs.scheduler import Scheduler
from personalcontext.storage.initialize import initialize_database


class DetachedWorkTests(unittest.IsolatedAsyncioTestCase):
    async def test_expired_handler_return_does_not_authorize_quiescence(self):
        started, release_work, work_done = threading.Event(), threading.Event(), threading.Event()
        allow_return = asyncio.Event()
        clock = [1000.0]
        detached = None

        def work():
            started.set()
            release_work.wait(5)
            work_done.set()

        async def handler(_key):
            nonlocal detached
            detached = asyncio.create_task(asyncio.to_thread(work))
            await allow_return.wait()

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            scheduler = Scheduler(path, {"synthetic": handler}, poll_interval=0.01)
            try:
                with patch("personalcontext.jobs.repository.time", SimpleNamespace(time=lambda: clock[0])):
                    await scheduler.enqueue("synthetic", "fixture")
                    await scheduler.start()
                    self.assertTrue(await asyncio.to_thread(started.wait, 2))
                    clock[0] = 1061.0
                    allow_return.set()
                    self.assertFalse(await scheduler.quiesce(timeout=2))
                    self.assertTrue(scheduler.task.done())
                    self.assertFalse(work_done.is_set())
                    with closing(sqlite3.connect(path)) as connection:
                        self.assertEqual(connection.execute("SELECT status FROM jobs").fetchone(), ("running",))
            finally:
                allow_return.set()
                release_work.set()
                if detached is not None:
                    await asyncio.wait_for(detached, 2)
                await scheduler.stop()
