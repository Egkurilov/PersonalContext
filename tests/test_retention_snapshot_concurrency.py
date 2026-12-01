"""Synthetic snapshot retries and writer availability during retention."""

import asyncio
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.snapshot_async import reconcile_snapshot
from personalcontext.ingest.deletion.snapshot_scan import scan_snapshot
from personalcontext.ingest.deletion.store import append_identity


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionSnapshotConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def setup_marked(self, root):
        event = await self.setup_journal_and_events(root)
        append_identity(root, event["event_id"], event["source_id"], event["source_event_key"])
        generation = await self.writer.submit(lambda c: c.execute(
            "SELECT value FROM app_metadata WHERE key='deletion:journal_generation'").fetchone()[0])
        recovery = self.latch.require_recovery()
        self.assertTrue(self.latch.drain())
        return generation, recovery, (event["event_id"],)

    async def test_changed_database_retries_then_removes_marked_event(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            generation, recovery, identities = await self.setup_marked(root)
            attempts = [0]
            def scan(path, store, cancelled, expected):
                snapshot = scan_snapshot(path, store, cancelled, expected)
                attempts[0] += 1
                if attempts[0] == 1:
                    with closing(sqlite3.connect(path)) as connection:
                        connection.execute("UPDATE events SET quality='estimated'")
                        connection.commit()
                return snapshot
            with patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan):
                await reconcile_snapshot(self.writer, root=root, latch=self.latch, generation=generation,
                                         identities=identities, recovery=recovery)
            self.assertEqual(attempts[0], 2)
            self.assertEqual(await self.counts(), (1, 1))
            self.assertTrue(self.latch.is_paused())

    async def test_writer_remains_available_while_snapshot_is_read(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            generation, recovery, identities = await self.setup_marked(root)
            started, release = threading.Event(), threading.Event()
            def scan(path, store, cancelled, expected):
                snapshot = scan_snapshot(path, store, cancelled, expected)
                started.set()
                if not release.wait(5):
                    snapshot.close()
                    raise RuntimeError("synthetic timeout")
                return snapshot
            try:
                with patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan):
                    task = asyncio.create_task(reconcile_snapshot(self.writer, root=root, latch=self.latch,
                                                   generation=generation, identities=identities, recovery=recovery))
                    self.assertTrue(await asyncio.to_thread(started.wait, 5))
                    self.assertEqual(await asyncio.wait_for(self.writer.submit(lambda c: c.execute("SELECT 1").fetchone()), 2), (1,))
                    release.set()
                    await asyncio.wait_for(task, 10)
                    self.assertEqual(await self.counts(), (1, 1))
            finally:
                release.set()

    async def test_repeated_concurrent_writes_fail_closed_after_three_scans(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            generation, recovery, identities = await self.setup_marked(root)
            attempts = [0]
            def scan(path, store, cancelled, expected):
                snapshot = scan_snapshot(path, store, cancelled, expected)
                attempts[0] += 1
                with closing(sqlite3.connect(path)) as connection:
                    quality = "estimated" if attempts[0] % 2 else "measured"
                    connection.execute("UPDATE events SET quality=?", (quality,))
                    connection.commit()
                return snapshot
            with (patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan),
                  self.assertRaisesRegex(RuntimeError, "changed repeatedly")):
                await reconcile_snapshot(self.writer, root=root, latch=self.latch, generation=generation,
                                         identities=identities, recovery=recovery)
            self.assertEqual(attempts[0], 3)
            self.assertEqual(await self.counts(), (2, 2))
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))

    async def test_old_marker_cannot_mask_missing_current_batch_identity(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            generation, recovery, identities = await self.setup_marked(root)
            append_identity(root, self.event["event_id"], self.source, self.event["source_event_key"])
            def remove_first(c):
                c.execute("DELETE FROM events WHERE event_id=?", (identities[0],))
                c.execute("DELETE FROM jobs WHERE idempotency_key=?", ("event:" + identities[0],))
            await self.writer.submit(remove_first)
            with self.assertRaisesRegex(RuntimeError, "Retention unavailable"):
                await reconcile_snapshot(self.writer, root=root, latch=self.latch, generation=generation,
                                         identities=identities, recovery=recovery)
            self.assertEqual(await self.counts(), (1, 1))
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
