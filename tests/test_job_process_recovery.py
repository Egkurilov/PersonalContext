"""A durable synthetic lease survives an abrupt scheduler process exit."""

import asyncio
import multiprocessing
import sqlite3
import tempfile
import unittest
from contextlib import closing
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from personalcontext.jobs import repository
from personalcontext.jobs.scheduler import Scheduler
from personalcontext.storage.initialize import initialize_database


def _hold_lease(path, pipe):
    async def run():
        async def hold(key):
            pipe.send(key)
            await asyncio.Event().wait()

        with patch.object(repository, "time", SimpleNamespace(time=lambda: 100.0)):
            scheduler = Scheduler(Path(path), {"fixture.v1": hold}, poll_interval=0.01)
            await scheduler.start()
            await scheduler.task

    asyncio.run(run())


class JobProcessRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_kill_with_lease_then_restart_and_reclaim_after_expiry(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "jobs.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                repository.enqueue(connection, "fixture.v1", "synthetic-job")
                connection.commit()
            parent, child = multiprocessing.get_context("spawn").Pipe()
            process = multiprocessing.get_context("spawn").Process(target=_hold_lease, args=(str(path), child))
            try:
                process.start()
                child.close()
                self.assertTrue(await asyncio.to_thread(parent.poll, 30), "scheduler did not claim job")
                self.assertEqual(parent.recv(), "synthetic-job")
                process.kill()
                await asyncio.to_thread(process.join, 10)
                self.assertFalse(process.is_alive())
                self.assertNotEqual(process.exitcode, 0)
                with closing(sqlite3.connect(path)) as connection:
                    status, attempts, token, until = connection.execute(
                        "SELECT status,attempts,lease_token,lease_until FROM jobs").fetchone()
                self.assertEqual((status, attempts, until), ("running", 1, 160.0))
                await self._restart(path, token)
            finally:
                if process.is_alive():
                    process.kill()
                    await asyncio.to_thread(process.join, 10)
                parent.close()

    async def _restart(self, path, old_token):
        clock = SimpleNamespace(value=159.0)
        completed = asyncio.Event()
        release = asyncio.Event()

        async def handle(key):
            self.assertEqual(key, "synthetic-job")
            completed.set()
            await release.wait()

        with patch.object(repository, "time", SimpleNamespace(time=lambda: clock.value)):
            scheduler = Scheduler(path, {"fixture.v1": handle}, poll_interval=0.01)
            await scheduler.start()
            try:
                await asyncio.sleep(0.1)
                self.assertFalse(completed.is_set())
                clock.value = 160.0
                await asyncio.wait_for(completed.wait(), 5)
                await scheduler.writer.submit(partial(repository.finish, key="synthetic-job", token=old_token,
                                                      attempts=1, succeeded=False))
                self.assertEqual(await scheduler.writer.submit(lambda c: c.execute(
                    "SELECT status,attempts FROM jobs").fetchone()), ("running", 2))
                release.set()
                for _ in range(100):
                    state = await scheduler.writer.submit(lambda c: c.execute(
                        "SELECT status,attempts FROM jobs").fetchone())
                    if state == ("done", 2):
                        break
                    await asyncio.sleep(0.01)
                self.assertEqual(state, ("done", 2))
            finally:
                release.set()
                await scheduler.stop()
