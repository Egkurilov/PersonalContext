"""A crash after a scheduled marker is recovered before capture starts."""

import asyncio
import os
import subprocess
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.binding import reconcile_bound
from personalcontext.ingest.deletion.store import load_store
from personalcontext.jobs.writer import Writer

_CHILD = """
import asyncio, os, sys
from pathlib import Path
from unittest.mock import patch
from personalcontext.ingest.deletion.automatic import run_automatic_expiry
from personalcontext.jobs.writer import Writer
from personalcontext.privacy.runtime.latch import CaptureLatch

async def run():
    writer = Writer(Path(sys.argv[1]))
    await writer.start()
    latch = CaptureLatch()
    clock = [1999, 1000]
    with (patch('personalcontext.ingest.deletion.automatic._wall_seconds', side_effect=lambda: clock[0]),
          patch('personalcontext.ingest.deletion.retention_clock._monotonic_seconds', side_effect=lambda: clock[1]),
          patch('personalcontext.ingest.deletion.snapshot_async.scan_snapshot', side_effect=lambda *_: os._exit(23))):
        await run_automatic_expiry(writer, root=Path(sys.argv[2]), latch=latch)
        clock[:] = [2059, 1060]
        await run_automatic_expiry(writer, root=Path(sys.argv[2]), latch=latch)
    os._exit(24)

asyncio.run(run())
"""


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionSnapshotCrashTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_crash_after_marker_recovers_event_and_job(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            await self.writer.close()
            try:
                child = await asyncio.to_thread(subprocess.run, [sys.executable, "-c", _CHILD, str(self.path), str(root)],
                                                capture_output=True, timeout=30, check=False)
                self.assertEqual(child.returncode, 23)
            finally:
                self.writer = Writer(self.path, on_storage_failure=self.latch.pause)
                await self.writer.start()
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertEqual(await self.writer.submit(partial(reconcile_bound, root=root)), 1)
            self.assertEqual(await self.counts(), (1, 1))
