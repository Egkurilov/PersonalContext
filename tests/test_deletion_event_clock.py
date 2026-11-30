"""Full-event deletion must reauthorize after waiting for the journal."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.delete_one import delete_one
from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class EventDeleteClockTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_expired_session_after_wait_cannot_append_marker(self):
        await self.check_denied(4000)

    async def test_backward_time_after_wait_cannot_append_marker(self):
        await self.check_denied(1016)

    async def test_invalid_time_after_wait_cannot_append_marker(self):
        await self.check_denied(True)

    async def test_successful_delete_uses_fresh_audit_time(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            result = await self.writer.submit(lambda db: delete_one(db, root=root, latch=self.latch,
                token=self.owner.token, csrf=self.owner.csrf, event_id=event, now=1017, clock=lambda: 1018))
            self.assertTrue(result)
            audit = await self.writer.submit(lambda db: db.execute(
                "SELECT occurred_at FROM security_audit WHERE event_type='event_delete'").fetchall())
            self.assertEqual(audit, [(1018,)])
            self.assertEqual(await self.counts(), (1, 1))

    async def check_denied(self, later):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            result = await self.writer.submit(lambda db: delete_one(db, root=root, latch=self.latch,
                token=self.owner.token, csrf=self.owner.csrf, event_id=event, now=1017, clock=lambda: later))
            self.assertFalse(result)
            self.assertEqual(len(load_store(root)[0]), 0)
            self.assertEqual(await self.counts(), (2, 2))
            self.assertTrue(self.latch.is_paused())
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))

    async def test_unrelated_running_job_prevents_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            await self.writer.submit(lambda db: db.execute("UPDATE jobs SET status='running' WHERE idempotency_key!=?",
                                                           ("event:" + event,)))
            result = await self.writer.submit(lambda db: delete_one(db, root=root, latch=self.latch,
                token=self.owner.token, csrf=self.owner.csrf, event_id=event, now=1017, clock=lambda: 1017))
            self.assertFalse(result)
            self.assertEqual(len(load_store(root)[0]), 0)
            self.assertEqual(await self.counts(), (2, 2))
