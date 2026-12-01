"""Authorization must remain valid immediately before the durable marker."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

import test_content_owner_delete as fixture

from personalcontext.ingest.deletion.content_delete import delete_content_one
from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ContentDeleteClockTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ContentOwnerDeleteTests.asyncSetUp
    asyncTearDown = fixture.ContentOwnerDeleteTests.asyncTearDown
    prepare = fixture.ContentOwnerDeleteTests.prepare
    submit = fixture.ContentOwnerDeleteTests.submit
    counts = fixture.ContentOwnerDeleteTests.counts
    setup_journal_and_events = fixture.ContentOwnerDeleteTests.setup_journal_and_events
    insert_content = fixture.ContentOwnerDeleteTests.insert_content

    async def test_expired_session_after_lock_wait_cannot_append_marker(self):
        await self.check_denied(4000)

    async def test_backward_time_after_lock_wait_cannot_append_marker(self):
        await self.check_denied(1016)

    async def test_invalid_time_after_lock_wait_cannot_append_marker(self):
        await self.check_denied(True)

    async def test_valid_fresh_time_is_used_for_owner_audit(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            await self.insert_content(event)
            operation = lambda db: delete_content_one(db, root=root, latch=self.latch, token=self.owner.token,
                csrf=self.owner.csrf, event_id=event, now=1017, clock=lambda: 1018)
            self.assertTrue(await self.writer.submit(operation))
            rows = await self.writer.submit(lambda db: db.execute(
                "SELECT occurred_at FROM security_audit WHERE event_type='event_delete'").fetchall())
            self.assertEqual(rows, [(1018,)])

    async def check_denied(self, later):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            await self.insert_content(event)
            operation = lambda db: delete_content_one(db, root=root, latch=self.latch, token=self.owner.token,
                csrf=self.owner.csrf, event_id=event, now=1017, clock=lambda: later)
            self.assertFalse(await self.writer.submit(operation))
            self.assertEqual(len(load_store(root)[0]), 0)
            self.assertEqual(await self.writer.submit(lambda db: db.execute("SELECT count(*) FROM contents").fetchone()), (1,))
            self.assertTrue(self.latch.is_paused())
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
