"""An expiry pass cannot remove more than its bounded set of synthetic rows."""

import os
import sys
import tempfile
import unittest
import uuid
from functools import partial
from pathlib import Path

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.expire_batch import expire_batch
from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ExpireBatchBoundTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_missing_journal_blocks_expiry(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            (root / "journal.bin").unlink()
            with self.assertRaises((ValueError, OSError)):
                await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=2000))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (2, 2))

    async def test_expiry_pass_is_limited_to_four_hundred(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            first = await self.setup_journal_and_events(root)

            def create_synthetic_rows(connection):
                connection.execute("UPDATE events SET expires_at=2000")
                columns = [row[1] for row in connection.execute("PRAGMA table_info(events)")]
                fields = ",".join(columns)
                select = ",".join("?" if name in ("event_id", "source_event_key", "job_key") else name
                                  for name in columns)
                for index in range(399):
                    event_id = str(uuid.uuid4())
                    key = "event:" + event_id
                    connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,'event.normalize.v1','pending')",
                                       (key,))
                    replacements = {"event_id": event_id, "source_event_key": f"synthetic-{index}", "job_key": key}
                    values = [replacements[name] for name in columns if name in replacements]
                    connection.execute(f"INSERT INTO events({fields}) SELECT {select} FROM events WHERE event_id=?",
                                       (*values, first["event_id"]))

            await self.writer.submit(create_synthetic_rows)
            self.assertEqual(await self.counts(), (401, 401))
            self.assertEqual(await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=2000)), 400)
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((1, 1), 400))
            self.assertEqual(await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=2000)), 1)
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((0, 0), 401))
