"""A synthetic expired event is processed by the real scheduler and writer."""

import asyncio
import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.automatic import automatic_expiry
from personalcontext.ingest.deletion.store import load_store
from personalcontext.jobs.maintenance import PeriodicMaintenance
from personalcontext.jobs.scheduler import Scheduler

MONO = "personalcontext.ingest.deletion.retention_clock._monotonic_seconds"


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionSchedulerTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_scheduler_runs_guarded_expiry_with_single_writer(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            await self.writer.close()
            scheduler = Scheduler(self.path, {}, poll_interval=0.01)
            self.writer = scheduler.writer
            clock = [1999, 1000]
            async def run():
                await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=clock[0]))
            scheduler.maintenance = PeriodicMaintenance(run, interval=0.02)
            try:
                with patch(MONO, side_effect=lambda: clock[1]):
                    await scheduler.start()
                    for _ in range(100):
                        anchored = await self.writer.submit(lambda c: c.execute(
                            "SELECT 1 FROM app_metadata WHERE key='retention.anchor.monotonic.v1'").fetchone())
                        if anchored:
                            break
                        await asyncio.sleep(0.01)
                    self.assertTrue(anchored)
                    clock[:] = [2059, 1060]
                    for _ in range(200):
                        if await self.counts() == (1, 1):
                            break
                        await asyncio.sleep(0.01)
                    self.assertEqual((await self.counts(), len(load_store(root)[0])), ((1, 1), 1))
                    self.assertTrue(self.latch.is_paused())
            finally:
                await scheduler.stop()
