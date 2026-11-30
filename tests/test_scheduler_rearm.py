"""A quiesced scheduler may restart only after protected recovery."""

import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.jobs import repository
from personalcontext.jobs.resume_quiesced import resume_quiesced
from personalcontext.jobs.scheduler import Scheduler
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.storage.initialize import initialize_database


class SchedulerRearmTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "synthetic.db"
        initialize_database(self.path)
        self.latch = CaptureLatch()
        self.scheduler = Scheduler(self.path, {}, poll_interval=0.01, capture_latch=self.latch)
        await self.scheduler.start()

    async def asyncTearDown(self):
        await self.scheduler.stop()
        self.directory.cleanup()

    async def test_rearm_requires_completed_recovery_and_keeps_capture_paused(self):
        processed = asyncio.Event()
        async def handler(_key):
            processed.set()
        self.scheduler.handlers["synthetic"] = handler
        self.assertTrue(await self.scheduler.quiesce(timeout=2, latch=self.latch))
        generation = self.latch.require_recovery()
        self.assertTrue(self.latch.drain())
        self.assertFalse(await resume_quiesced(self.scheduler, self.latch, generation))
        self.assertTrue(self.latch.recovery_completed(generation))
        self.assertFalse(await resume_quiesced(self.scheduler, self.latch, generation + 1))
        self.assertTrue(await resume_quiesced(self.scheduler, self.latch, generation))
        self.assertFalse(self.scheduler.task.done())
        self.assertTrue(self.latch.is_paused())
        self.assertFalse(await resume_quiesced(self.scheduler, self.latch, generation))
        await self.scheduler.enqueue("synthetic", "synthetic")
        await asyncio.wait_for(processed.wait(), 2)

    async def test_active_handler_cannot_be_rearmed(self):
        started, release = asyncio.Event(), asyncio.Event()
        async def handler(_key):
            started.set()
            await release.wait()
        self.scheduler.handlers["synthetic"] = handler
        await self.scheduler.enqueue("synthetic", "synthetic")
        await asyncio.wait_for(started.wait(), 2)
        try:
            self.assertFalse(await self.scheduler.quiesce(timeout=0.05, latch=self.latch))
            generation = self.latch.require_recovery()
            self.assertTrue(self.latch.drain())
            self.assertTrue(self.latch.recovery_completed(generation))
            self.assertFalse(await resume_quiesced(self.scheduler, self.latch, generation))
        finally:
            release.set()
        self.assertTrue(await self.scheduler.quiesce(timeout=2, latch=self.latch))

    async def test_running_lease_prevents_rearm(self):
        self.assertTrue(await self.scheduler.quiesce(timeout=2, latch=self.latch))
        await self.scheduler.writer.submit(lambda db: db.execute(
            "INSERT INTO jobs(idempotency_key,kind,status,attempts,lease_token,lease_until) "
            "VALUES ('synthetic','synthetic','running',1,?,1)", ("a" * 32,)))
        generation = self.latch.require_recovery()
        self.assertTrue(self.latch.drain())
        self.assertTrue(self.latch.recovery_completed(generation))
        self.assertFalse(await resume_quiesced(self.scheduler, self.latch, generation))

    async def test_shutdown_during_writer_check_prevents_rearm(self):
        self.assertTrue(await self.scheduler.quiesce(timeout=2, latch=self.latch))
        generation = self.latch.require_recovery()
        self.assertTrue(self.latch.drain())
        self.assertTrue(self.latch.recovery_completed(generation))
        entered, release = threading.Event(), threading.Event()
        original = repository.has_running
        def delayed(db):
            entered.set()
            release.wait(5)
            return original(db)
        with patch("personalcontext.jobs.repository.has_running", side_effect=delayed):
            rearming = asyncio.create_task(resume_quiesced(self.scheduler, self.latch, generation))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 2))
                stopping = asyncio.create_task(self.scheduler.stop())
                await asyncio.sleep(0)
            finally:
                release.set()
            self.assertFalse(await rearming)
            await stopping

    async def test_concurrent_rearm_creates_only_one_task(self):
        self.assertTrue(await self.scheduler.quiesce(timeout=2, latch=self.latch))
        generation = self.latch.require_recovery()
        self.assertTrue(self.latch.drain())
        self.assertTrue(self.latch.recovery_completed(generation))
        result = await asyncio.gather(resume_quiesced(self.scheduler, self.latch, generation),
                                      resume_quiesced(self.scheduler, self.latch, generation))
        self.assertEqual(sorted(result), [False, True])
