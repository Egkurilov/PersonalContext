"""Cancellation never resumes capture or closes a reader still used by the writer."""

import asyncio
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.snapshot_async import reconcile_snapshot
from personalcontext.ingest.deletion.snapshot_commit import commit_snapshot
from personalcontext.ingest.deletion.snapshot_scan import scan_snapshot
from personalcontext.ingest.deletion.store import append_identity


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionSnapshotCancellationTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_cancel_during_scan_stops_reader_and_keeps_recovery_required(self):
        started, finished = threading.Event(), threading.Event()
        recovery = self.latch.require_recovery()
        self.assertTrue(self.latch.drain())
        def scan(_path, _root, cancelled, _generation):
            started.set()
            cancelled.wait(5)
            finished.set()
            raise RuntimeError("synthetic cancellation")
        with patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan):
            task = asyncio.create_task(reconcile_snapshot(self.writer, root=Path("unused"), latch=self.latch,
                                           generation="synthetic", identities=(), recovery=recovery))
            self.assertTrue(await asyncio.to_thread(started.wait, 5))
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertTrue(await asyncio.to_thread(finished.wait, 5))
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))

    async def test_cancel_during_writer_commit_keeps_reader_open_until_writer_finishes(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = await self.setup_journal_and_events(root)
            append_identity(root, event["event_id"], event["source_id"], event["source_event_key"])
            snapshot = await asyncio.to_thread(scan_snapshot, self.path, root, threading.Event())
            started, release = threading.Event(), threading.Event()
            recovery = self.latch.require_recovery()
            self.assertTrue(self.latch.drain())
            def commit(_connection, *, root, snapshot):
                started.set()
                if not release.wait(5):
                    raise RuntimeError("synthetic timeout")
                return commit_snapshot(_connection, root=root, snapshot=snapshot)
            try:
                with (patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", return_value=snapshot),
                      patch("personalcontext.ingest.deletion.snapshot_async.commit_snapshot", side_effect=commit)):
                    task = asyncio.create_task(reconcile_snapshot(self.writer, root=root, latch=self.latch,
                                                   generation="synthetic", identities=(event["event_id"],), recovery=recovery))
                    self.assertTrue(await asyncio.to_thread(started.wait, 5))
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                    self.assertIsNotNone(snapshot.connection.execute("SELECT 1").fetchone())
                    release.set()
                    await self.writer.submit(lambda _c: None)
                    with self.assertRaises(sqlite3.ProgrammingError):
                        snapshot.connection.execute("SELECT 1")
                    self.assertEqual(await self.counts(), (1, 1))
                    self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
            finally:
                release.set()

    async def test_cancelled_scan_that_returns_late_closes_its_reader(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = await self.setup_journal_and_events(root)
            append_identity(root, event["event_id"], event["source_id"], event["source_event_key"])
            snapshot = await asyncio.to_thread(scan_snapshot, self.path, root, threading.Event())
            started, release = threading.Event(), threading.Event()
            recovery = self.latch.require_recovery()
            def scan(*_args):
                started.set()
                release.wait(5)
                return snapshot
            try:
                with patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan):
                    task = asyncio.create_task(reconcile_snapshot(self.writer, root=root, latch=self.latch,
                                                   generation="synthetic", identities=(event["event_id"],), recovery=recovery))
                    self.assertTrue(await asyncio.to_thread(started.wait, 5))
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                    release.set()
                    async with asyncio.timeout(5):
                        while True:
                            try:
                                snapshot.connection.execute("SELECT 1")
                            except sqlite3.ProgrammingError:
                                break
                            await asyncio.sleep(0.01)
                    self.assertEqual(await self.counts(), (2, 2))
            finally:
                release.set()
