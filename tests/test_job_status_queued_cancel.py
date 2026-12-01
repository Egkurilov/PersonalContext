"""Cancelling a queued status writer operation releases admission safely."""

import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.jobs import status_http, status_writer
from personalcontext.jobs.writer import Writer
from personalcontext.storage.initialize import initialize_database


class QueuedStatusCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_queued_write_never_runs_and_slot_recovers(self):
        started, release = threading.Event(), threading.Event()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            writer = Writer(path)
            await writer.start()

            def block(_connection):
                started.set()
                release.wait(10)

            blocker = writer.submit_future(block)
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 5))
                with (patch.object(status_http, "scan", return_value=object()),
                      patch.object(status_writer, "finish_snapshot") as finish):
                    request = asyncio.create_task(status_http._guarded_count(writer, None, object()))
                    async with asyncio.timeout(5):
                        while writer.queue.qsize() == 0:
                            await asyncio.sleep(0.01)
                    next(iter(status_http._TASKS)).cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await request
                    async with asyncio.timeout(5):
                        while not status_http._SLOT.acquire(blocking=False):
                            await asyncio.sleep(0.01)
                    status_http._SLOT.release()
                    release.set()
                    await asyncio.wrap_future(blocker)
                    await writer.submit(lambda _connection: None)
                    finish.assert_not_called()
            finally:
                release.set()
                await writer.close()
