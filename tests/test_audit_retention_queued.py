"""Audit expiry rechecks synthetic clocks after waiting for the writer."""

import asyncio
import threading
import unittest
from unittest.mock import patch

import test_audit_retention_warmup as fixture

from personalcontext.audit.record import RETENTION
from personalcontext.audit.retention import AuditHousekeeping


class AuditQueuedClockTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.AuditWarmupTests.asyncSetUp
    asyncTearDown = fixture.AuditWarmupTests.asyncTearDown
    count = fixture.AuditWarmupTests.count

    async def run_queued(self, *, failure):
        await self.writer.submit(lambda c: c.execute("UPDATE security_audit SET occurred_at=40"))
        wall, mono = [RETENTION + 2], [1000.0]
        entered, release = threading.Event(), threading.Event()
        failed = asyncio.Event()
        self.house = AuditHousekeeping(self.writer, clock=lambda: wall[0], interval=0.01, on_failure=failed.set)

        def block(_connection):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("synthetic test timed out")

        with patch("personalcontext.audit.retention._monotonic", side_effect=lambda: mono[0]):
            await self.house.start()
            blocker = asyncio.create_task(self.writer.submit(block))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 5))
                wall[0], mono[0] = RETENTION + 62, 1060.0
                for _ in range(200):
                    if self.writer.queue.qsize():
                        break
                    await asyncio.sleep(0.01)
                self.assertGreater(self.writer.queue.qsize(), 0)
                if failure is None:
                    self.house.interval = 3600
                wall[0] = RETENTION + (2 if failure == "rollback" else 130 if failure == "forward" else 63)
                mono[0] = 1059.0 if failure == "monotonic" else 1061.0
            finally:
                release.set()
            await blocker
            if failure is not None:
                await asyncio.wait_for(failed.wait(), 2)
                with self.assertRaises(RuntimeError):
                    await self.house.task
                self.assertEqual(await self.count(), 1)
            else:
                for _ in range(100):
                    if await self.count() == 0:
                        break
                    await asyncio.sleep(0.01)
                self.assertEqual(await self.count(), 0)
            watermark = await self.writer.submit(lambda c: c.execute(
                "SELECT value FROM app_metadata WHERE key='audit.retention.clock.v1'").fetchone())
            self.assertEqual(watermark, None if failure is not None else (str(RETENTION + 63),))

    async def test_clock_rollback_in_queue_never_purges(self):
        await self.run_queued(failure="rollback")

    async def test_forward_jump_in_queue_never_purges(self):
        await self.run_queued(failure="forward")

    async def test_monotonic_reset_in_queue_never_purges(self):
        await self.run_queued(failure="monotonic")

    async def test_normal_queue_delay_uses_fresh_time(self):
        await self.run_queued(failure=None)

    async def test_startup_queue_delay_does_not_count_as_clock_warmup(self):
        wall, mono = [RETENTION + 2], [1000.0]
        entered, release = threading.Event(), threading.Event()
        self.house = AuditHousekeeping(self.writer, clock=lambda: wall[0], interval=0.01)

        def block(_connection):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("synthetic test timed out")

        with patch("personalcontext.audit.retention._monotonic", side_effect=lambda: mono[0]):
            blocker = asyncio.create_task(self.writer.submit(block))
            self.assertTrue(await asyncio.to_thread(entered.wait, 5))
            startup = asyncio.create_task(self.house.start())
            try:
                for _ in range(200):
                    if self.writer.queue.qsize():
                        break
                    await asyncio.sleep(0.01)
                self.assertGreater(self.writer.queue.qsize(), 0)
                wall[0], mono[0] = RETENTION + 62, 1060.0
            finally:
                release.set()
            await blocker
            await startup
            await asyncio.sleep(0.05)
            self.assertEqual(await self.count(), 1)
