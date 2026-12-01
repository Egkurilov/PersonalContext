"""Owner deletion rechecks mutable state after acquiring the journal lock."""

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.auth.owner_sessions import revoke_session
from personalcontext.ingest.deletion.binding import reconcile_bound
from personalcontext.ingest.deletion.delete_one import delete_one
from personalcontext.ingest.deletion.store import append_identity, load_store
from personalcontext.ingest.deletion.store_guard import protected_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class EventDeleteRaceTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_revocation_after_preflight_does_not_append_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]

            @contextmanager
            def revoke_while_waiting(path):
                with protected_store(path), closing(sqlite3.connect(self.path)) as db:
                    self.assertTrue(revoke_session(db, self.owner.token))
                    db.commit()
                    yield

            with patch("personalcontext.ingest.deletion.delete_one.protected_store", side_effect=revoke_while_waiting):
                result = await self.writer.submit(lambda db: delete_one(db, root=root, latch=self.latch,
                    token=self.owner.token, csrf=self.owner.csrf, event_id=event, now=1017, clock=lambda: 1017))
            self.assertFalse(result)
            self.assertEqual(len(load_store(root)[0]), 0)
            self.assertEqual(await self.counts(), (2, 2))
            self.assertTrue(self.latch.is_paused())
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))

    async def test_unrelated_running_job_blocks_marked_event_reconciliation(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            source, source_key = await self.writer.submit(lambda db: db.execute(
                "SELECT source_id,source_event_key FROM events WHERE event_id=?", (event,)).fetchone())
            append_identity(root, event, source, source_key)
            await self.writer.submit(lambda db: db.execute("UPDATE jobs SET status='running' WHERE idempotency_key!=?",
                                                           ("event:" + event,)))
            with self.assertRaises(ValueError):
                await self.writer.submit(lambda db: reconcile_bound(db, root=root))
            self.assertEqual(await self.counts(), (2, 2))
