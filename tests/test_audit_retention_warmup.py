"""Synthetic audit cleanup waits for a stable clock after application start."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.audit.record import RETENTION
from personalcontext.audit.retention import AuditHousekeeping
from personalcontext.jobs.writer import Writer
from personalcontext.storage.initialize import initialize_database


class AuditWarmupTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "synthetic.db"
        initialize_database(self.path)
        self.writer = Writer(self.path)
        await self.writer.start()
        await self.writer.submit(lambda c: c.execute(
            "INSERT INTO security_audit(event_type,actor,status,occurred_at,correlation_id) "
            "VALUES ('owner_login','owner','success',1,?)", ("0" * 36,)))
        self.house = None

    async def asyncTearDown(self):
        if self.house is not None:
            await self.house.stop()
        await self.writer.close()
        self.directory.cleanup()

    async def count(self):
        return await self.writer.submit(lambda c: c.execute("SELECT count(*) FROM security_audit").fetchone()[0])

    async def test_waits_until_60_monotonic_seconds_before_first_delete(self):
        wall, mono = [RETENTION + 2], [1000.0]
        self.house = AuditHousekeeping(self.writer, clock=lambda: wall[0], interval=0.01)
        with patch("personalcontext.audit.retention._monotonic", side_effect=lambda: mono[0]):
            await self.house.start()
            self.assertEqual(await self.count(), 1)
            wall[0], mono[0] = RETENTION + 61, 1059.0
            await asyncio.sleep(0.05)
            self.assertEqual(await self.count(), 1)
            wall[0], mono[0] = RETENTION + 62, 1060.0
            for _ in range(100):
                if await self.count() == 0:
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(await self.count(), 0)
            watermark = await self.writer.submit(lambda c: c.execute(
                "SELECT value FROM app_metadata WHERE key='audit.retention.clock.v1'").fetchone())
            self.assertEqual(watermark, (str(RETENTION + 62),))

    async def test_corrected_startup_clock_fails_closed_without_poisoning_watermark(self):
        wall, mono = [RETENTION + 200], [1000.0]
        await self.writer.submit(lambda c: c.execute(
            "INSERT INTO app_metadata(key,value) VALUES ('audit.retention.clock.v1',?)", (str(RETENTION + 1),)))
        failed = asyncio.Event()
        self.house = AuditHousekeeping(self.writer, clock=lambda: wall[0], interval=0.01, on_failure=failed.set)
        with patch("personalcontext.audit.retention._monotonic", side_effect=lambda: mono[0]):
            await self.house.start()
            wall[0], mono[0] = RETENTION + 2, 1001.0
            await asyncio.wait_for(failed.wait(), 2)
            with self.assertRaises(RuntimeError):
                await self.house.task
            self.assertEqual(await self.count(), 1)
            watermark = await self.writer.submit(lambda c: c.execute(
                "SELECT value FROM app_metadata WHERE key='audit.retention.clock.v1'").fetchone())
            self.assertEqual(watermark, (str(RETENTION + 1),))
            await self.house.stop()
            self.house = AuditHousekeeping(self.writer, clock=lambda: wall[0], interval=0.01)
            await self.house.start()
            self.assertEqual(await self.count(), 1)

    async def test_forward_jump_during_warmup_stops_without_deletion(self):
        wall, mono = [RETENTION + 2], [1000.0]
        failed = asyncio.Event()
        self.house = AuditHousekeeping(self.writer, clock=lambda: wall[0], interval=0.01, on_failure=failed.set)
        with patch("personalcontext.audit.retention._monotonic", side_effect=lambda: mono[0]):
            await self.house.start()
            wall[0], mono[0] = RETENTION + 102, 1001.0
            await asyncio.wait_for(failed.wait(), 2)
            with self.assertRaises(RuntimeError):
                await self.house.task
            self.assertEqual(await self.count(), 1)
