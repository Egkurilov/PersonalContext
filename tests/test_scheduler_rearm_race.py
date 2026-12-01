"""An old quiescence wait cannot claim that a restarted scheduler is stopped."""

import asyncio
import unittest
from unittest.mock import patch

import test_scheduler_rearm as fixture

from personalcontext.jobs.resume_quiesced import resume_quiesced
from personalcontext.privacy.runtime.latch import CaptureLatch


class SchedulerRearmRaceTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.SchedulerRearmTests.asyncSetUp
    asyncTearDown = fixture.SchedulerRearmTests.asyncTearDown

    async def test_unrelated_latch_cannot_authorize_rearm(self):
        other = CaptureLatch()
        self.assertFalse(await self.scheduler.quiesce(timeout=2, latch=other))
        self.assertFalse(self.scheduler.stopping.is_set())
        self.assertTrue(await self.scheduler.quiesce(timeout=2, latch=self.latch))
        generation = other.require_recovery()
        self.assertTrue(other.drain())
        self.assertTrue(other.recovery_completed(generation))
        self.assertFalse(await resume_quiesced(self.scheduler, other, generation))
        self.assertFalse(await self.scheduler.quiesce(timeout=2, latch=other))
        self.assertTrue(self.scheduler.stopping.is_set())

    async def test_newer_pause_invalidates_completed_recovery(self):
        self.assertTrue(await self.scheduler.quiesce(timeout=2, latch=self.latch))
        generation = self.latch.require_recovery()
        self.assertTrue(self.latch.drain())
        self.assertTrue(self.latch.recovery_completed(generation))
        self.latch.pause()
        self.assertFalse(await resume_quiesced(self.scheduler, self.latch, generation))
        self.assertFalse(await resume_quiesced(self.scheduler, self.latch, self.latch.generation()))
        self.assertTrue(self.scheduler.stopping.is_set())

    async def test_old_quiescence_result_is_invalidated_by_rearm(self):
        self.assertTrue(await self.scheduler.quiesce(timeout=2, latch=self.latch))
        generation = self.latch.require_recovery()
        self.assertTrue(self.latch.drain())
        self.assertTrue(self.latch.recovery_completed(generation))
        finished_check, release = asyncio.Event(), asyncio.Event()
        submit, calls = self.scheduler.writer.submit, 0

        async def delayed(operation):
            nonlocal calls
            calls += 1
            first = calls == 1
            result = await submit(operation)
            if first:
                finished_check.set()
                await release.wait()
            return result

        with patch.object(self.scheduler.writer, "submit", side_effect=delayed):
            waiting = asyncio.create_task(self.scheduler.quiesce(timeout=2, latch=self.latch))
            try:
                await asyncio.wait_for(finished_check.wait(), 2)
                self.assertTrue(await resume_quiesced(self.scheduler, self.latch, generation))
            finally:
                release.set()
            self.assertFalse(await waiting)
            self.assertFalse(self.scheduler.task.done())
            self.assertTrue(self.latch.is_paused())
