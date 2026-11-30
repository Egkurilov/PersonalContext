"""Synthetic overload must distinguish rejectable work from safety work."""

import asyncio
import queue
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.jobs.queue_admission import WriterOverloaded
from personalcontext.jobs.writer import Writer
from personalcontext.storage.initialize import initialize_database


class WriterBackpressureTests(unittest.IsolatedAsyncioTestCase):
    async def test_safety_failure_during_admission_is_not_retryable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            writer = Writer(path)
            await writer.start()
            def failing_put(_item):
                writer.safety_failed.set()
                raise queue.Full
            try:
                with patch.object(writer.queue, "put_nowait", side_effect=failing_put), self.assertRaises(RuntimeError) as caught:
                    await writer.submit_rejectable(lambda _connection: None)
                self.assertIs(type(caught.exception), RuntimeError)
                self.assertEqual(str(caught.exception), "Writer safety unavailable")
            finally:
                await writer.close()

    async def test_stopped_writer_is_not_treated_as_transient_overload(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            failures = []
            writer = Writer(path, on_storage_failure=lambda: failures.append(True))
            await writer.start()
            await writer.close()
            with self.assertRaises(RuntimeError) as caught:
                await writer.submit_rejectable(lambda _connection: None)
            self.assertIs(type(caught.exception), RuntimeError)
            self.assertEqual(failures, [True])

    async def test_operation_cannot_impersonate_rejected_admission(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            writer = Writer(path)
            await writer.start()
            def failing(_connection):
                raise WriterOverloaded("synthetic")
            try:
                with self.assertRaises(RuntimeError) as caught:
                    await writer.submit_rejectable(failing)
                self.assertIs(type(caught.exception), RuntimeError)
            finally:
                await writer.close()

    async def test_rejectable_queue_full_does_not_trigger_failure_or_run_work(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            failures, ran = [], []
            writer = Writer(path, capacity=1, on_storage_failure=lambda: failures.append(True))
            await writer.start()
            started, release = threading.Event(), threading.Event()
            def block(_connection):
                started.set()
                if not release.wait(5):
                    raise TimeoutError("synthetic timeout")
            first = writer.submit_future(block)
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                second = writer.submit_future(lambda _connection: None)
                with self.assertRaises(WriterOverloaded):
                    await writer.submit_rejectable(lambda _connection: ran.append(True))
                self.assertEqual(failures, [])
                release.set()
                await asyncio.wrap_future(first)
                await asyncio.wrap_future(second)
                self.assertEqual(ran, [])
                self.assertEqual(await writer.submit_rejectable(lambda _connection: 7), 7)
            finally:
                release.set()
                await writer.close()

    async def test_safety_critical_queue_full_still_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            failures = []
            writer = Writer(path, capacity=1, on_storage_failure=lambda: failures.append(True))
            await writer.start()
            started, release = threading.Event(), threading.Event()
            def block(_connection):
                started.set()
                release.wait(5)
            writer.submit_future(block)
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                writer.submit_future(lambda _connection: None)
                with self.assertRaises(WriterOverloaded):
                    await writer.submit(lambda _connection: None)
                self.assertEqual(failures, [True])
            finally:
                release.set()
                await writer.close()
