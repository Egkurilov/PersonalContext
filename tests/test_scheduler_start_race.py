"""Concurrent startup must not orphan a scheduler task."""

import asyncio
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.jobs.scheduler import Scheduler
from personalcontext.storage.initialize import initialize_database


class SchedulerStartRaceTests(unittest.IsolatedAsyncioTestCase):
    async def test_completed_writer_startup_error_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            with patch("personalcontext.jobs.writer.sqlite3.connect", side_effect=sqlite3.OperationalError("synthetic")):
                scheduler = Scheduler(path, {})
                try:
                    with self.assertRaises(sqlite3.OperationalError):
                        await asyncio.wait_for(asyncio.wrap_future(scheduler.writer.ready), 2)
                    with self.assertRaises(sqlite3.OperationalError):
                        await scheduler.start()
                finally:
                    await scheduler.stop()

    async def test_real_writer_readiness_allows_one_concurrent_start(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            entered, release = threading.Event(), threading.Event()
            connect = sqlite3.connect

            def waiting_connect(*args, **kwargs):
                entered.set()
                release.wait(5)
                return connect(*args, **kwargs)

            with patch("personalcontext.jobs.writer.sqlite3.connect", side_effect=waiting_connect):
                scheduler = Scheduler(path, {}, poll_interval=0.01)
                starts = []
                try:
                    self.assertTrue(await asyncio.to_thread(entered.wait, 2))
                    starts = [asyncio.create_task(scheduler.start()) for _ in range(2)]
                    await asyncio.sleep(0)
                    release.set()
                    outcomes = await asyncio.wait_for(asyncio.gather(*starts, return_exceptions=True), 2)
                    self.assertEqual(sum(value is None for value in outcomes), 1)
                    self.assertEqual(sum(isinstance(value, RuntimeError) for value in outcomes), 1)
                    self.assertTrue(await scheduler.enqueue("synthetic", "fixture"))
                finally:
                    release.set()
                    await asyncio.gather(*starts, return_exceptions=True)
                    await scheduler.stop()

    async def test_simultaneous_starts_create_only_one_scheduler(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            scheduler = Scheduler(path, {}, poll_interval=0.01)
            both_entered, release = asyncio.Event(), asyncio.Event()
            entered = 0

            async def waiting():
                nonlocal entered
                entered += 1
                if entered == 2:
                    both_entered.set()
                await release.wait()

            starts = []
            try:
                with patch.object(scheduler.writer, "start", side_effect=waiting):
                    starts = [asyncio.create_task(scheduler.start()) for _ in range(2)]
                    await asyncio.wait_for(both_entered.wait(), 2)
                    release.set()
                    outcomes = await asyncio.gather(*starts, return_exceptions=True)
                self.assertEqual(sum(value is None for value in outcomes), 1)
                self.assertEqual(sum(isinstance(value, RuntimeError) for value in outcomes), 1)
                tasks = [task for task in asyncio.all_tasks() if task.get_name() == "job-scheduler"]
                self.assertEqual(tasks, [scheduler.task])
            finally:
                release.set()
                await asyncio.gather(*starts, return_exceptions=True)
                await scheduler.stop()
                orphans = [task for task in asyncio.all_tasks() if task.get_name() == "job-scheduler"]
                if orphans:
                    await asyncio.wait_for(asyncio.gather(*orphans, return_exceptions=True), 2)

    async def test_stop_during_start_prevents_scheduler_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            scheduler = Scheduler(path, {}, poll_interval=0.01)
            entered, release = asyncio.Event(), asyncio.Event()

            async def waiting():
                entered.set()
                await release.wait()

            with patch.object(scheduler.writer, "start", side_effect=waiting):
                start = asyncio.create_task(scheduler.start())
                try:
                    await asyncio.wait_for(entered.wait(), 2)
                    await scheduler.stop()
                    release.set()
                    with self.assertRaises(RuntimeError):
                        await start
                    self.assertIsNone(scheduler.task)
                finally:
                    release.set()
                    await asyncio.gather(start, return_exceptions=True)
                    await scheduler.stop()
