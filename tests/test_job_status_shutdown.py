"""Forced task cancellation must not free an active reader or writer slot."""

import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from personalcontext.jobs import status_http, status_writer
from personalcontext.jobs.writer import Writer
from personalcontext.storage.initialize import initialize_database


class StatusShutdownTests(unittest.IsolatedAsyncioTestCase):
    async def wait_for_slot(self):
        async with asyncio.timeout(5):
            while not status_http._SLOT.acquire(blocking=False):
                await asyncio.sleep(0.01)
        status_http._SLOT.release()

    async def test_internal_cancellation_waits_for_actual_reader_thread(self):
        started, release, exited = threading.Event(), threading.Event(), threading.Event()
        writer = SimpleNamespace(path=Path("unused"))

        def blocked_scan(*_args):
            started.set()
            release.wait(10)
            exited.set()

        with patch.object(status_http, "scan", side_effect=blocked_scan):
            request = asyncio.create_task(status_http._guarded_count(writer, None, object()))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 5))
                inner = next(iter(status_http._TASKS))
                inner.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await request
                await asyncio.sleep(0)
                acquired = status_http._SLOT.acquire(blocking=False)
                if acquired:
                    status_http._SLOT.release()
                self.assertFalse(acquired)
            finally:
                release.set()
                self.assertTrue(await asyncio.to_thread(exited.wait, 5))
                await self.wait_for_slot()

    async def test_internal_cancellation_waits_for_actual_writer_operation(self):
        started, release, exited = threading.Event(), threading.Event(), threading.Event()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            writer = Writer(path)
            await writer.start()

            def blocked_finish(*_args):
                started.set()
                release.wait(10)
                exited.set()
                return {"pending": 0}

            try:
                with (patch.object(status_http, "scan", return_value=object()),
                      patch.object(status_writer, "finish_snapshot", side_effect=blocked_finish)):
                    request = asyncio.create_task(status_http._guarded_count(writer, None, object()))
                    self.assertTrue(await asyncio.to_thread(started.wait, 5))
                    inner = next(iter(status_http._TASKS))
                    inner.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await request
                    await asyncio.sleep(0)
                    acquired = status_http._SLOT.acquire(blocking=False)
                    if acquired:
                        status_http._SLOT.release()
                    self.assertFalse(acquired)
            finally:
                release.set()
                self.assertTrue(await asyncio.to_thread(exited.wait, 5))
                await writer.close()
                await self.wait_for_slot()
