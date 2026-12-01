"""A killed synthetic scheduler recovers only after its lease expires."""

import asyncio
import sqlite3
import sys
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

_CHILD = """
import asyncio, sys
from pathlib import Path
from personalcontext.jobs.scheduler import Scheduler

async def run():
    async def handler(key, token):
        print('handler-started', flush=True)
        await asyncio.Event().wait()
        return True
    scheduler = Scheduler(Path(sys.argv[1]), {}, leased_handlers={'synthetic': handler}, poll_interval=0.01)
    await scheduler.start()
    await scheduler.enqueue('synthetic', 'synthetic-crash')
    await asyncio.Event().wait()

asyncio.run(run())
"""


class KilledHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_reclaim_after_killed_scheduler_and_reject_stale_lease(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-c", _CHILD, str(path), stdout=asyncio.subprocess.PIPE)
            try:
                self.assertIsNotNone(process.stdout)
                line = await asyncio.wait_for(process.stdout.readline(), 15)
                self.assertEqual(line.strip(), b"handler-started")
            finally:
                if process.returncode is None:
                    process.kill()
                await asyncio.wait_for(process.wait(), 10)
            self.assertNotEqual(process.returncode, 0)
            with closing(sqlite3.connect(path)) as connection:
                status, attempts, old_token, deadline = connection.execute(
                    "SELECT status,attempts,lease_token,lease_until FROM jobs").fetchone()
            self.assertEqual((status, attempts), ("running", 1))
            self.assertTrue(old_token)
            clock = [deadline - 1]
            called, release = asyncio.Event(), asyncio.Event()
            tokens = []

            async def handler(_key, token):
                tokens.append(token)
                called.set()
                await release.wait()
                return True

            with patch.object(repository, "time", SimpleNamespace(time=lambda: clock[0])):
                scheduler = Scheduler(path, {}, leased_handlers={"synthetic": handler}, poll_interval=0.01)
                try:
                    await scheduler.start()
                    claim = await scheduler.writer.submit(partial(repository.claim, kinds=("synthetic",), lease_seconds=60))
                    self.assertIsNone(claim)
                    self.assertFalse(called.is_set())
                    clock[0] = deadline
                    await asyncio.wait_for(called.wait(), 5)
                    await scheduler.writer.submit(partial(repository.finish, key="synthetic-crash",
                                                          token=old_token, attempts=1, succeeded=True))
                    row = await scheduler.writer.submit(lambda c: c.execute(
                        "SELECT status,attempts,lease_token FROM jobs").fetchone())
                    self.assertEqual(row, ("running", 2, tokens[0]))
                    release.set()
                    await scheduler.stop()
                finally:
                    release.set()
                    if not scheduler.writer.closed:
                        await scheduler.stop()
                self.assertEqual(len(tokens), 1)
                self.assertNotEqual(tokens[0], old_token)
                with closing(sqlite3.connect(path)) as connection:
                    self.assertEqual(connection.execute("SELECT status,attempts FROM jobs").fetchone(), ("done", 2))
