"""Quiescence must stop cooperative work before releasing its exact lease."""

import asyncio
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from functools import partial
from pathlib import Path
from unittest.mock import patch

from personalcontext.jobs import repository
from personalcontext.jobs.scheduler import Scheduler
from personalcontext.storage.initialize import initialize_database


class SchedulerQuiesceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "jobs.db"
        initialize_database(self.path)
        self.scheduler = None

    async def asyncTearDown(self):
        if self.scheduler is not None:
            await self.scheduler.stop()
        self.directory.cleanup()

    def job(self):
        with closing(sqlite3.connect(self.path)) as connection:
            return connection.execute("SELECT status,attempts,lease_token FROM jobs WHERE idempotency_key='synthetic'").fetchone()

    async def test_cooperative_handler_is_stopped_and_lease_returned(self):
        started, cancelled = asyncio.Event(), asyncio.Event()

        async def handler(_key):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        self.scheduler = Scheduler(self.path, {"synthetic": handler}, poll_interval=0.01)
        await self.scheduler.enqueue("synthetic", "synthetic")
        await self.scheduler.start()
        await asyncio.wait_for(started.wait(), 2)
        self.assertTrue(await self.scheduler.quiesce(timeout=2))
        self.assertTrue(cancelled.is_set())
        self.assertEqual(self.job(), ("pending", 0, None))
        with self.assertRaisesRegex(RuntimeError, "cannot be restarted"):
            await self.scheduler.start()

    async def test_cancellation_resistant_handler_blocks_quiescence(self):
        started, release = asyncio.Event(), asyncio.Event()

        async def handler(_key):
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                await release.wait()

        self.scheduler = Scheduler(self.path, {"synthetic": handler}, poll_interval=0.01)
        await self.scheduler.enqueue("synthetic", "synthetic")
        await self.scheduler.start()
        await asyncio.wait_for(started.wait(), 2)
        try:
            self.assertFalse(await self.scheduler.quiesce(timeout=0.1))
            self.assertEqual(self.job()[0], "running")
            await self.scheduler.writer.submit(partial(repository.release, key="synthetic", token="wrong", attempts=1))
            self.assertEqual(self.job()[0], "running")
        finally:
            release.set()
        self.assertTrue(await self.scheduler.quiesce(timeout=2))

    async def test_claim_finishing_after_quiesce_does_not_start_handler(self):
        entered, release = threading.Event(), threading.Event()
        called = asyncio.Event()
        claim = repository.claim

        def delayed(*args, **kwargs):
            entered.set()
            release.wait(5)
            return claim(*args, **kwargs)

        async def handler(_key):
            called.set()

        self.scheduler = Scheduler(self.path, {"synthetic": handler}, poll_interval=0.01)
        await self.scheduler.enqueue("synthetic", "synthetic")
        with patch("personalcontext.jobs.repository.claim", side_effect=delayed):
            await self.scheduler.start()
            self.assertTrue(await asyncio.to_thread(entered.wait, 2))
            task = asyncio.create_task(self.scheduler.quiesce(timeout=2))
            await asyncio.sleep(0)
            release.set()
            self.assertTrue(await task)
        self.assertFalse(called.is_set())
        self.assertEqual(self.job(), ("pending", 0, None))
