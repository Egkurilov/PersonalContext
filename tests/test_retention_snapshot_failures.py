"""Fail-closed synthetic snapshot reconciliation and transactional deletion."""

import asyncio
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.snapshot_commit import commit_snapshot
from personalcontext.ingest.deletion.snapshot_scan import scan_snapshot
from personalcontext.ingest.deletion.store import append_identity


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionSnapshotFailuresTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def mark(self, root):
        event = await self.setup_journal_and_events(root)
        append_identity(root, event["event_id"], event["source_id"], event["source_event_key"])

    async def test_marked_running_job_blocks_snapshot(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.mark(root)
            await self.writer.submit(lambda c: c.execute("UPDATE jobs SET status='running'"))
            with self.assertRaises(ValueError):
                await asyncio.to_thread(scan_snapshot, self.path, root, threading.Event())
            self.assertEqual(await self.counts(), (2, 2))

    async def test_unmarked_running_job_started_after_marker_blocks_snapshot(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.mark(root)
            await self.writer.submit(lambda c: c.execute(
                "UPDATE jobs SET status='running' WHERE idempotency_key=?", ("event:" + self.event["event_id"],)))
            snapshot = None
            try:
                with self.assertRaises(ValueError):
                    snapshot = await asyncio.to_thread(scan_snapshot, self.path, root, threading.Event())
            finally:
                if snapshot is not None:
                    snapshot.close()
            self.assertEqual(await self.counts(), (2, 2))

    async def test_job_delete_failure_rolls_back_event_delete(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.mark(root)
            await self.writer.submit(lambda c: c.execute(
                "CREATE TRIGGER synthetic_failure BEFORE DELETE ON jobs BEGIN SELECT RAISE(ABORT,'failure'); END"))
            snapshot = await asyncio.to_thread(scan_snapshot, self.path, root, threading.Event())
            try:
                with self.assertRaises(sqlite3.IntegrityError):
                    await self.writer.submit(partial(commit_snapshot, root=root, snapshot=snapshot))
                self.assertEqual(await self.counts(), (2, 2))
            finally:
                snapshot.close()

    async def test_unmarked_job_started_after_scan_invalidates_commit(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.mark(root)
            snapshot = await asyncio.to_thread(scan_snapshot, self.path, root, threading.Event())
            try:
                await self.writer.submit(lambda c: c.execute(
                    "UPDATE jobs SET status='running' WHERE idempotency_key=?", ("event:" + self.event["event_id"],)))
                self.assertIsNone(await self.writer.submit(partial(commit_snapshot, root=root, snapshot=snapshot)))
                retry = None
                try:
                    with self.assertRaises(ValueError):
                        retry = await asyncio.to_thread(scan_snapshot, self.path, root, threading.Event())
                finally:
                    if retry is not None:
                        retry.close()
                self.assertEqual(await self.counts(), (2, 2))
            finally:
                snapshot.close()

    async def test_missing_journal_after_scan_prevents_commit(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.mark(root)
            snapshot = await asyncio.to_thread(scan_snapshot, self.path, root, threading.Event())
            try:
                (root / "journal.bin").unlink()
                with self.assertRaises((ValueError, OSError)):
                    await self.writer.submit(partial(commit_snapshot, root=root, snapshot=snapshot))
                self.assertEqual(await self.counts(), (2, 2))
            finally:
                snapshot.close()
