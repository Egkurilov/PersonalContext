"""Synthetic status authorization can invalidate an in-flight retention scan."""

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.snapshot_async import reconcile_snapshot
from personalcontext.ingest.deletion.snapshot_scan import scan_snapshot
from personalcontext.ingest.deletion.store import append_identity, load_store
from personalcontext.jobs.status_counts import authorize_and_empty
from personalcontext.jobs.status_writer import status_authorization


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionStatusContentionTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_status_session_update_on_writer_does_not_invalidate_ledger(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = await self.setup_journal_and_events(root)
            append_identity(root, event["event_id"], event["source_id"], event["source_event_key"])
            generation = await self.writer.submit(lambda c: c.execute(
                "SELECT value FROM app_metadata WHERE key='deletion:journal_generation'").fetchone()[0])
            recovery = self.latch.require_recovery()
            self.assertTrue(self.latch.drain())
            attempts = [0]
            def scan(path, store, cancelled, expected):
                snapshot = scan_snapshot(path, store, cancelled, expected)
                attempts[0] += 1
                for instant in (1018, 1019, 1020):
                    with patch("personalcontext.jobs.status_writer._now", return_value=instant):
                        result = self.writer.submit_future(partial(status_authorization, token=self.owner.token)).result(5)
                    if result != (True, False):
                        snapshot.close()
                        raise RuntimeError("Synthetic status authorization failed")
                return snapshot
            with patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan):
                await reconcile_snapshot(self.writer, root=root, latch=self.latch, generation=generation,
                                         identities=(event["event_id"],), recovery=recovery)
            self.assertEqual(attempts[0], 1)
            self.assertEqual(await self.counts(), (1, 1))
            self.assertTrue(self.latch.is_paused())

    async def test_external_status_updates_can_exhaust_snapshot_retries(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = await self.setup_journal_and_events(root)
            append_identity(root, event["event_id"], event["source_id"], event["source_event_key"])
            generation = await self.writer.submit(lambda c: c.execute(
                "SELECT value FROM app_metadata WHERE key='deletion:journal_generation'").fetchone()[0])
            recovery = self.latch.require_recovery()
            self.assertTrue(self.latch.drain())
            attempts = [0]
            def scan(path, store, cancelled, expected):
                snapshot = scan_snapshot(path, store, cancelled, expected)
                attempts[0] += 1
                with closing(sqlite3.connect(path)) as connection:
                    result = authorize_and_empty(connection, self.owner.token, 1017 + attempts[0])
                    connection.commit()
                if result != (True, False):
                    snapshot.close()
                    raise RuntimeError("Synthetic status authorization failed")
                return snapshot
            with (patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan),
                  self.assertRaisesRegex(RuntimeError, "changed repeatedly")):
                await reconcile_snapshot(self.writer, root=root, latch=self.latch, generation=generation,
                                         identities=(event["event_id"],), recovery=recovery)
            self.assertEqual(attempts[0], 3)
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
