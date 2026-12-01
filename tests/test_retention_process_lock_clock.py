"""A different process cannot make queued retention use stale time."""

import asyncio
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.automatic import (
    automatic_expiry,
    run_automatic_expiry,
)
from personalcontext.ingest.deletion.retention_clock import (
    RetentionClockError,
    observe_retention_time,
)
from personalcontext.ingest.deletion.store import load_store

_LOCKER = """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1], isolation_level=None)
db.execute('BEGIN IMMEDIATE')
print('locked', flush=True)
sys.stdin.readline()
db.rollback()
db.close()
"""


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionProcessLockClockTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_clock_rollback_behind_process_lock_preserves_events(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            wall, mono = [1999], [1000]
            entered = threading.Event()
            with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=lambda: wall[0]),
                  patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: mono[0])):
                self.assertEqual(await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=1999)), 0)
                process = await asyncio.to_thread(
                    subprocess.Popen, [sys.executable, "-c", _LOCKER, str(self.path)],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, creationflags=subprocess.CREATE_NO_WINDOW,
                )
                try:
                    assert process.stdout is not None and process.stdin is not None
                    self.assertEqual(await asyncio.wait_for(asyncio.to_thread(process.stdout.readline), 5), "locked\n")

                    def observe(*args, **kwargs):
                        entered.set()
                        return observe_retention_time(*args, **kwargs)

                    wall[0], mono[0] = 2059, 1060
                    with patch("personalcontext.ingest.deletion.automatic.observe_retention_time", side_effect=observe):
                        operation = asyncio.create_task(run_automatic_expiry(self.writer, root=root, latch=self.latch))
                        try:
                            self.assertTrue(await asyncio.to_thread(entered.wait, 3))
                            await asyncio.sleep(0.1)
                            self.assertFalse(operation.done())
                            wall[0], mono[0] = 1999, 1061
                        finally:
                            process.stdin.write("release\n")
                            process.stdin.flush()
                        with self.assertRaises(RetentionClockError):
                            await operation
                    self.assertEqual(await asyncio.to_thread(process.wait, 5), 0)
                finally:
                    if process.poll() is None:
                        process.kill()
                        await asyncio.to_thread(process.wait)
                    for stream in (process.stdin, process.stdout, process.stderr):
                        if stream is not None:
                            stream.close()
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(len(load_store(root)[0]), 0)
