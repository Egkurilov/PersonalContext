"""Fatal writer failures must not leave requests or capture running."""

import asyncio
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from personalcontext.jobs.writer import Writer
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.storage.initialize import initialize_database


class WriterFatalTests(unittest.IsolatedAsyncioTestCase):
    async def test_fatal_operation_pauses_rejects_queue_and_rolls_back(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            latch = CaptureLatch()
            self.assertTrue(latch.resume_if_unchanged(latch.generation()))
            writer = Writer(path, on_storage_failure=latch.pause)
            await writer.start()
            started, release = threading.Event(), threading.Event()

            def fatal(connection):
                connection.execute("INSERT INTO app_metadata VALUES ('fixture', 'synthetic')")
                started.set()
                release.wait(5)
                raise SystemExit("synthetic fatal operation")

            first = writer.submit_future(fatal)
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                second = writer.submit_future(lambda c: c.execute("INSERT INTO app_metadata VALUES ('queued', 'synthetic')"))
                release.set()
                for future in (first, second):
                    with self.assertRaises(RuntimeError):
                        await asyncio.wait_for(asyncio.wrap_future(future), 2)
                self.assertTrue(latch.is_paused())
            finally:
                release.set()
                await writer.close()
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM app_metadata WHERE key IN ('fixture','queued')").fetchone()[0], 0)

    async def test_fatal_failure_callback_stops_writer(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)

            def broken_pause():
                raise SystemExit("synthetic callback failure")

            writer = Writer(path, on_storage_failure=broken_pause)
            await writer.start()

            def fail(_connection):
                raise sqlite3.OperationalError("synthetic database failure")

            try:
                with self.assertRaises(sqlite3.OperationalError):
                    await asyncio.wait_for(writer.submit(fail), 2)
                self.assertTrue(writer.safety_failed.is_set())
            finally:
                await writer.close()

    async def test_fatal_startup_failure_settles_ready(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            latch = CaptureLatch()
            self.assertTrue(latch.resume_if_unchanged(latch.generation()))
            with patch("personalcontext.jobs.writer.sqlite3.connect", side_effect=SystemExit("synthetic startup")):
                writer = Writer(path, on_storage_failure=latch.pause)
                try:
                    with self.assertRaises(RuntimeError):
                        await asyncio.wait_for(writer.start(), 2)
                    self.assertTrue(latch.is_paused())
                finally:
                    await writer.close()

    async def test_startup_failure_rejects_work_queued_before_ready(self):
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
                    cancelled = writer.submit_future(lambda _connection: None)
                    self.assertTrue(cancelled.cancel())
                    pending = writer.submit_future(lambda _connection: None)
                    unlocked = []
                    def check_lock(_future):
                        acquired = writer.lock.acquire(blocking=False)
                        unlocked.append(acquired)
                        if acquired:
                            writer.lock.release()

                    pending.add_done_callback(check_lock)
                    release.set()
                    with self.assertRaises(sqlite3.OperationalError):
                        await asyncio.wait_for(writer.start(), 2)
                    with self.assertRaises(RuntimeError):
                        await asyncio.wait_for(asyncio.wrap_future(pending), 2)
                    self.assertTrue(cancelled.cancelled())
                    self.assertEqual(unlocked, [True])
                finally:
                    release.set()
                    await writer.close()
