"""Cancelling one startup waiter must not cancel the shared writer readiness."""

import asyncio
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.jobs.writer import Writer
from personalcontext.storage.initialize import initialize_database


class WriterStartCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_waiter_preserves_later_startup_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            started, release = threading.Event(), threading.Event()

            def failing_connect(*_args, **_kwargs):
                started.set()
                release.wait(5)
                raise sqlite3.OperationalError("synthetic startup failure")

            with patch("personalcontext.jobs.writer.sqlite3.connect", side_effect=failing_connect):
                writer = Writer(path)
                try:
                    self.assertTrue(await asyncio.to_thread(started.wait, 2))
                    waiter = asyncio.create_task(writer.start())
                    await asyncio.sleep(0)
                    waiter.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await waiter
                    release.set()
                    with self.assertRaises(sqlite3.OperationalError):
                        await asyncio.wait_for(writer.start(), 2)
                finally:
                    release.set()
                    await writer.close()

    async def test_cancelled_waiter_does_not_disable_writer(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            started, release = threading.Event(), threading.Event()
            connect = sqlite3.connect

            def slow_connect(*args, **kwargs):
                started.set()
                release.wait(5)
                return connect(*args, **kwargs)

            with patch("personalcontext.jobs.writer.sqlite3.connect", side_effect=slow_connect):
                writer = Writer(path)
                try:
                    self.assertTrue(await asyncio.to_thread(started.wait, 2))
                    waiter = asyncio.create_task(writer.start())
                    await asyncio.sleep(0)
                    waiter.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await waiter
                    release.set()
                    await asyncio.wait_for(writer.start(), 2)
                    self.assertEqual(await asyncio.wait_for(writer.submit(lambda _c: 7), 2), 7)
                finally:
                    release.set()
                    await writer.close()
