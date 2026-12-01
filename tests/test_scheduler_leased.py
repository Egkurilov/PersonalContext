"""Synthetic leased handlers must receive their exact claim and acknowledge only success."""

import asyncio
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from personalcontext.jobs.scheduler import Scheduler
from personalcontext.storage.initialize import initialize_database


class LeasedHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "jobs.db"
        initialize_database(self.path)
        self.scheduler = None

    async def asyncTearDown(self):
        if self.scheduler is not None:
            await self.scheduler.stop()
        self.directory.cleanup()

    async def run_handler(self, result):
        seen = []
        called = asyncio.Event()

        async def handler(key, token):
            with closing(sqlite3.connect(self.path)) as connection:
                row = connection.execute("SELECT status,lease_token FROM jobs WHERE idempotency_key=?", (key,)).fetchone()
            seen.append((key, token, row))
            called.set()
            return result

        self.scheduler = Scheduler(self.path, {}, leased_handlers={"synthetic": handler}, poll_interval=0.01)
        await self.scheduler.enqueue("synthetic", "synthetic-key")
        await self.scheduler.start()
        await asyncio.wait_for(called.wait(), 2)
        for _ in range(100):
            row = await self.scheduler.writer.submit(lambda c: c.execute(
                "SELECT status,attempts FROM jobs WHERE idempotency_key='synthetic-key'").fetchone())
            if row[0] != "running":
                break
            await asyncio.sleep(0.01)
        self.assertEqual(seen[0][0], "synthetic-key")
        self.assertEqual(seen[0][2], ("running", seen[0][1]))
        return row

    async def test_true_completes_exact_lease(self):
        self.assertEqual(await self.run_handler(True), ("done", 1))

    async def test_false_retries_instead_of_acknowledging(self):
        self.assertEqual(await self.run_handler(False), ("pending", 1))

    async def test_missing_ack_does_not_count_as_success(self):
        self.assertEqual(await self.run_handler(None), ("pending", 1))

    async def test_duplicate_kind_is_rejected_before_starting_writer(self):
        async def ordinary(_key):
            pass
        async def leased(_key, _token):
            return True
        with self.assertRaises(ValueError):
            Scheduler(self.path, {"synthetic": ordinary}, leased_handlers={"synthetic": leased})
