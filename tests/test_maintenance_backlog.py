"""Maintenance can drain a full batch promptly without a busy loop."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from personalcontext.jobs import maintenance
from personalcontext.jobs.scheduler import Scheduler
from personalcontext.storage.initialize import initialize_database


class MaintenanceBacklogTests(unittest.IsolatedAsyncioTestCase):
    async def test_full_batch_gets_short_retry_then_normal_cadence(self):
        now, outcomes, calls = [100.0], iter((True, True, False, False)), []

        async def run():
            calls.append(now[0])
            return next(outcomes)

        task = maintenance.PeriodicMaintenance(run, interval=60, retry_interval=1)
        with patch.object(maintenance, "asyncio", SimpleNamespace(get_running_loop=lambda: SimpleNamespace(time=lambda: now[0]))):
            await task.tick()
            now[0] = 100.9
            await task.tick()
            self.assertEqual(calls, [100.0])
            now[0] = 101.0
            await task.tick()
            now[0] = 102.0
            await task.tick()
            now[0] = 161.9
            await task.tick()
            self.assertEqual(calls, [100.0, 101.0, 102.0])
            now[0] = 162.0
            await task.tick()
            self.assertEqual(calls, [100.0, 101.0, 102.0, 162.0])

    async def test_bad_retry_interval_is_rejected(self):
        async def run():
            return True

        for value in (0, -1, float("inf"), float("nan"), 61, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                maintenance.PeriodicMaintenance(run, interval=60, retry_interval=value)

    async def test_scheduler_can_run_a_job_between_backlog_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            order, second = [], asyncio.Event()

            async def run():
                order.append("pass")
                if order.count("pass") == 2:
                    second.set()
                    return False
                return True

            async def handler(_key):
                order.append("job")

            scheduler = Scheduler(path, {"synthetic": handler}, poll_interval=0.01)
            scheduler.maintenance = maintenance.PeriodicMaintenance(run, interval=60, retry_interval=0.05)
            try:
                await scheduler.enqueue("synthetic", "synthetic")
                await scheduler.start()
                await asyncio.wait_for(second.wait(), 5)
                self.assertEqual(order[:3], ["pass", "job", "pass"])
            finally:
                await scheduler.stop()
