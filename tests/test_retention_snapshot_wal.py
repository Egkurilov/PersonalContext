"""Synthetic WAL growth and release while retention holds a read snapshot."""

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
class RetentionSnapshotWalTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_unrecognized_writes_grow_wal_snapshot_retries_and_checkpoint_completes(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = await self.setup_journal_and_events(root)
            append_identity(root, event["event_id"], event["source_id"], event["source_event_key"])
            generation = await self.writer.submit(lambda c: c.execute(
                "SELECT value FROM app_metadata WHERE key='deletion:journal_generation'").fetchone()[0])
            recovery = self.latch.require_recovery()
            self.assertTrue(self.latch.drain())
            started, release = threading.Event(), threading.Event()
            attempts = [0]
            def scan(path, store, cancelled, expected):
                snapshot = scan_snapshot(path, store, cancelled, expected)
                attempts[0] += 1
                if attempts[0] == 1:
                    started.set()
                    if not release.wait(10):
                        snapshot.close()
                        raise RuntimeError("synthetic timeout")
                return snapshot
            try:
                with patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan):
                    task = asyncio.create_task(reconcile_snapshot(self.writer, root=root, latch=self.latch,
                        generation=generation, identities=(event["event_id"],), recovery=recovery))
                    self.assertTrue(await asyncio.to_thread(started.wait, 5))
                    wal = Path(str(self.path) + "-wal")
                    before = wal.stat().st_size
                    for index in range(50):
                        await self.writer.submit(lambda c, value=index: c.execute(
                            "INSERT INTO app_metadata(key,value) VALUES ('synthetic.wal',?) "
                            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(value),)))
                    self.assertGreater(wal.stat().st_size, before)
                    release.set()
                    await asyncio.wait_for(task, 10)
                    self.assertEqual(attempts[0], 2)
                    self.assertEqual(await self.counts(), (1, 1))
                with closing(sqlite3.connect(self.path, timeout=5)) as connection:
                    self.assertEqual(connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0], 0)
                self.assertEqual(wal.stat().st_size, 0)
            finally:
                release.set()
