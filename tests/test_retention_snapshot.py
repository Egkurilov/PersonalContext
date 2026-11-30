"""Synthetic off-writer reconciliation rejects stale snapshots."""

import asyncio
import os
import sys
import tempfile
import threading
import unittest
import uuid
from functools import partial
from pathlib import Path

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.snapshot_commit import commit_snapshot
from personalcontext.ingest.deletion.snapshot_scan import scan_snapshot
from personalcontext.ingest.deletion.store import append_identity


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionSnapshotTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def marked_snapshot(self, root):
        first = await self.setup_journal_and_events(root)
        append_identity(root, first["event_id"], first["source_id"], first["source_event_key"])
        return await asyncio.to_thread(scan_snapshot, self.path, root, threading.Event())

    async def test_unchanged_snapshot_deletes_only_marked_event_and_job(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            snapshot = await self.marked_snapshot(root)
            try:
                self.assertEqual(await self.writer.submit(partial(commit_snapshot, root=root, snapshot=snapshot)), 1)
                self.assertEqual(await self.counts(), (1, 1))
            finally:
                snapshot.close()

    async def test_committed_database_change_rejects_snapshot_without_deletion(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            snapshot = await self.marked_snapshot(root)
            try:
                await self.writer.submit(lambda c: c.execute("UPDATE events SET quality='estimated'"))
                self.assertIsNone(await self.writer.submit(partial(commit_snapshot, root=root, snapshot=snapshot)))
                self.assertEqual(await self.counts(), (2, 2))
            finally:
                snapshot.close()

    async def test_changed_journal_rejects_snapshot_without_deletion(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            snapshot = await self.marked_snapshot(root)
            try:
                append_identity(root, str(uuid.uuid4()), self.source, "synthetic-new")
                self.assertIsNone(await self.writer.submit(partial(commit_snapshot, root=root, snapshot=snapshot)))
                self.assertEqual(await self.counts(), (2, 2))
            finally:
                snapshot.close()
