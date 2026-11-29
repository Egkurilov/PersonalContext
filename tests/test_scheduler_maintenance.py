"""The existing scheduler runs maintenance between jobs and stops safely."""

import asyncio
import tempfile
import unittest
from pathlib import Path

from personalcontext.jobs.maintenance import PeriodicMaintenance
from personalcontext.jobs.scheduler import Scheduler
from personalcontext.storage.initialize import initialize_database


class SchedulerMaintenanceTests(unittest.IsolatedAsyncioTestCase):
    async def test_periodic_work_waits_for_active_job_and_stops(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.db"
            initialize_database(path)
            started, release, first = asyncio.Event(), asyncio.Event(), asyncio.Event()
            calls = []
            async def handler(_key):
                started.set()
                await release.wait()
            async def maintain():
                calls.append(1)
                first.set()
            scheduler = Scheduler(path, {"synthetic": handler}, poll_interval=0.01)
            scheduler.maintenance = PeriodicMaintenance(maintain, interval=0.02)
            try:
                await scheduler.start()
                await asyncio.wait_for(first.wait(), 2)
                await scheduler.enqueue("synthetic", "fixture")
                await asyncio.wait_for(started.wait(), 2)
                count = len(calls)
                await asyncio.sleep(0.08)
                self.assertEqual(len(calls), count)
                release.set()
                for _ in range(30):
                    if len(calls) > count:
                        break
                    await asyncio.sleep(0.01)
                self.assertGreater(len(calls), count)
            finally:
                release.set()
                await scheduler.stop()
            count = len(calls)
            await asyncio.sleep(0.05)
            self.assertEqual(len(calls), count)

    async def test_maintenance_failure_stops_scheduler_and_calls_failure_handler(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.db"
            initialize_database(path)
            failed = asyncio.Event()
            async def maintain():
                raise ValueError("synthetic")
            scheduler = Scheduler(path, {}, on_storage_failure=failed.set)
            scheduler.maintenance = PeriodicMaintenance(maintain, interval=0.02)
            try:
                await scheduler.start()
                with self.assertRaises(ValueError):
                    await asyncio.wait_for(scheduler.task, 2)
                self.assertTrue(failed.is_set())
            finally:
                try:
                    await scheduler.stop()
                except ValueError:
                    pass
