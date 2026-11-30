"""Capacity authorization must not invalidate an unrelated retention snapshot."""

import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.capacity_status.authorize import authorize_capacity
from personalcontext.ingest.deletion.snapshot_async import reconcile_snapshot
from personalcontext.ingest.deletion.snapshot_scan import scan_snapshot
from personalcontext.ingest.deletion.store import append_identity


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionCapacityContentionTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_capacity_authorizations_do_not_exhaust_retention_retries(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = await self.setup_journal_and_events(root)
            append_identity(root, event["event_id"], event["source_id"], event["source_event_key"])
            generation = await self.writer.submit(lambda db: db.execute(
                "SELECT value FROM app_metadata WHERE key='deletion:journal_generation'").fetchone()[0])
            recovery = self.latch.require_recovery()
            self.assertTrue(self.latch.drain())
            attempts = [0]
            def scan(path, store, cancelled, expected):
                snapshot = scan_snapshot(path, store, cancelled, expected)
                attempts[0] += 1
                for instant in (1018, 1019, 1020):
                    with patch("personalcontext.ingest.deletion.capacity_status.authorize.time", SimpleNamespace(time=lambda value=instant: value)):
                        allowed = self.writer.submit_future(partial(authorize_capacity, token=self.owner.token)).result(5)
                    if not allowed:
                        snapshot.close()
                        raise RuntimeError("Synthetic authorization failed")
                return snapshot
            with patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan):
                await reconcile_snapshot(self.writer, root=root, latch=self.latch, generation=generation,
                                         identities=(event["event_id"],), recovery=recovery)
            self.assertEqual(attempts[0], 1)
            self.assertEqual(await self.counts(), (1, 1))
            self.assertTrue(self.latch.is_paused())
