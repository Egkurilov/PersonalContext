"""A clock correction during startup cannot start audit housekeeping."""

import asyncio
import threading
import unittest
from unittest.mock import patch

import test_audit_retention_warmup as fixture

from personalcontext.audit.record import RETENTION
from personalcontext.audit.retention import AuditHousekeeping


class AuditStartupQueueTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.AuditWarmupTests.asyncSetUp
    asyncTearDown = fixture.AuditWarmupTests.asyncTearDown
    count = fixture.AuditWarmupTests.count

    async def test_clock_rollback_while_startup_waits_fails_closed(self):
        wall, mono = [RETENTION + 200], [1000.0]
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
                wall[0], mono[0] = RETENTION + 2, 1001.0
            finally:
                release.set()
            await blocker
            with self.assertRaisesRegex(ValueError, "clock"):
                await startup
            self.assertEqual(await self.count(), 1)
            self.assertIsNone(self.house.task)
