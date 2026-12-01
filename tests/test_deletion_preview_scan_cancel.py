"""A cancelled preview must not release an active journal scan slot."""

import asyncio
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.ingest.deletion.preview import journal
from personalcontext.ingest.deletion.preview.snapshot import PreviewSnapshot
from personalcontext.privacy.runtime.latch import CaptureLatch


class PreviewScanCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_scan_keeps_single_slot_until_thread_stops(self):
        started, release, done = threading.Event(), threading.Event(), threading.Event()
        def delayed(*_args):
            started.set()
            try:
                release.wait(5)
            finally:
                done.set()
        selected = PreviewSnapshot({"scope": "event", "events": 1, "contents": 0, "jobs": 1},
                                   1, 2, 0, "a" * 32, ("synthetic", "synthetic"))
        with patch("personalcontext.ingest.deletion.preview.journal._scan", side_effect=delayed):
            task = asyncio.create_task(journal.verify(Path("synthetic"), CaptureLatch(), "synthetic", selected))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                with self.assertRaises(RuntimeError):
                    await journal.verify(Path("synthetic"), CaptureLatch(), "synthetic", selected)
            finally:
                release.set()
            self.assertTrue(await asyncio.to_thread(done.wait, 2))
            for _ in range(100):
                if journal._SLOT.acquire(blocking=False):
                    journal._SLOT.release()
                    break
                await asyncio.sleep(0.01)
            else:
                self.fail("Journal slot was not released")
