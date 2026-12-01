"""A failed SQLite rollback must signal the capture safety latch."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from personalcontext.jobs.writer import Writer
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.storage.initialize import initialize_database


class WriterRollbackFailureTests(unittest.IsolatedAsyncioTestCase):
    async def test_database_error_with_failed_rollback_signals_once(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            failures = []
            writer = Writer(path, on_storage_failure=lambda: failures.append(True))
            await writer.start()

            def fail(connection):
                connection.close()
                connection.execute("SELECT 1")

            try:
                with self.assertRaises(sqlite3.ProgrammingError):
                    await writer.submit(fail)
                self.assertEqual(failures, [True])
            finally:
                await writer.close()

    async def test_failed_rollback_pauses_capture_and_stops_writer(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            latch = CaptureLatch()
            self.assertTrue(latch.resume_if_unchanged(latch.generation()))
            writer = Writer(path, on_storage_failure=latch.pause)
            await writer.start()

            def fail(connection):
                connection.execute("INSERT INTO app_metadata VALUES ('fixture', 'synthetic')")
                connection.close()
                raise ValueError("synthetic callback failure")

            try:
                with self.assertRaises(sqlite3.ProgrammingError):
                    await writer.submit(fail)
                self.assertTrue(latch.is_paused())
            finally:
                await writer.close()
            with self.assertRaises(RuntimeError):
                await writer.submit(lambda _connection: None)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM app_metadata WHERE key='fixture'").fetchone()[0], 0)

    async def test_successful_rollback_keeps_writer_and_capture_available(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            latch = CaptureLatch()
            self.assertTrue(latch.resume_if_unchanged(latch.generation()))
            writer = Writer(path, on_storage_failure=latch.pause)
            await writer.start()

            def fail(connection):
                connection.execute("INSERT INTO app_metadata VALUES ('fixture', 'synthetic')")
                raise ValueError("synthetic callback failure")

            try:
                with self.assertRaises(ValueError):
                    await writer.submit(fail)
                self.assertFalse(latch.is_paused())
                count = await writer.submit(lambda c: c.execute(
                    "SELECT count(*) FROM app_metadata WHERE key='fixture'").fetchone()[0])
                self.assertEqual(count, 0)
            finally:
                await writer.close()
