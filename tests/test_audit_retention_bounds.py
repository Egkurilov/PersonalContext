"""Bounded audit retention with synthetic timestamps and no user data."""

import asyncio
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

from personalcontext.audit.record import RETENTION, record_audit
from personalcontext.audit.retention import AuditHousekeeping, prune_audit
from personalcontext.jobs.writer import Writer
from personalcontext.storage.initialize import initialize_database


class AuditRetentionBoundsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "synthetic.db"
        initialize_database(self.path)
        self.writer = Writer(self.path)
        await self.writer.start()

    async def asyncTearDown(self):
        await self.writer.close()
        self.directory.cleanup()

    async def test_record_does_not_unboundedly_prune_and_pass_is_bounded(self):
        def seed(c):
            c.executemany("INSERT INTO security_audit(event_type,actor,status,occurred_at,correlation_id) "
                          "VALUES ('owner_login','owner','success',1,?)", ((f"{i:036d}",) for i in range(401)))
        await self.writer.submit(seed)
        def write(c):
            c.execute("BEGIN IMMEDIATE")
            record_audit(c, "owner_login", "owner", RETENTION + 2)
        await self.writer.submit(write)
        count = lambda c: c.execute("SELECT count(*) FROM security_audit").fetchone()[0]
        self.assertEqual(await self.writer.submit(count), 402)
        self.assertEqual(await self.writer.submit(partial(prune_audit, now=RETENTION + 2)), 400)
        self.assertEqual(await self.writer.submit(count), 2)
        self.assertEqual(await self.writer.submit(partial(prune_audit, now=RETENTION + 2)), 1)

    async def test_live_forward_clock_jump_fails_before_purge(self):
        clock = [RETENTION + 100]
        mono = [1000.0]
        def seed(c):
            c.execute("INSERT INTO security_audit(event_type,actor,status,occurred_at,correlation_id) "
                      "VALUES ('owner_login','owner','success',100,?)", ("0" * 36,))
        await self.writer.submit(seed)
        failed = asyncio.Event()
        house = AuditHousekeeping(self.writer, clock=lambda: clock[0], interval=0.01, on_failure=failed.set)
        with patch("personalcontext.audit.retention._monotonic", side_effect=lambda: mono[0]):
            await house.start()
            clock[0] += RETENTION
            mono[0] += 1
            await asyncio.wait_for(failed.wait(), 2)
            with self.assertRaises(RuntimeError):
                await house.task
            self.assertEqual(await self.writer.submit(lambda c: c.execute("SELECT count(*) FROM security_audit").fetchone()[0]), 1)
            await house.stop()

    async def test_full_batch_is_followed_by_another_pass(self):
        def seed(c):
            c.executemany("INSERT INTO security_audit(event_type,actor,status,occurred_at,correlation_id) "
                          "VALUES ('owner_login','owner','success',1,?)", ((f"{i:036d}",) for i in range(401)))
        await self.writer.submit(seed)
        house = AuditHousekeeping(self.writer, clock=lambda: RETENTION + 2, interval=0.02)
        with patch("personalcontext.audit.retention._WARMUP", 0):
            try:
                await house.start()
                count = lambda c: c.execute("SELECT count(*) FROM security_audit").fetchone()[0]
                for _ in range(100):
                    if await self.writer.submit(count) == 0:
                        break
                    await asyncio.sleep(0.01)
                self.assertEqual(await self.writer.submit(count), 0)
            finally:
                await house.stop()

    async def test_live_clock_rollback_stops_housekeeping(self):
        clock, mono = [1000], [500.0]
        failed = asyncio.Event()
        house = AuditHousekeeping(self.writer, clock=lambda: clock[0], interval=0.01, on_failure=failed.set)
        with patch("personalcontext.audit.retention._monotonic", side_effect=lambda: mono[0]):
            await house.start()
            clock[0] -= 1
            mono[0] += 1
            await asyncio.wait_for(failed.wait(), 2)
            with self.assertRaises(RuntimeError):
                await house.task
            await house.stop()
