"""Writer-local ledger writes invalidate a synthetic retention scan."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.snapshot_async import reconcile_snapshot
from personalcontext.ingest.deletion.snapshot_scan import scan_snapshot
from personalcontext.ingest.deletion.store import append_identity


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionWriterChangeTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_writer_ledger_change_retries_before_deletion(self):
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
                if attempts[0] == 1:
                    self.writer.submit_future(lambda c: c.execute("UPDATE events SET quality='estimated'")).result(5)
                return snapshot
            with patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan):
                await reconcile_snapshot(self.writer, root=root, latch=self.latch, generation=generation,
                                         identities=(event["event_id"],), recovery=recovery)
            self.assertEqual(attempts[0], 2)
            self.assertEqual(await self.counts(), (1, 1))
            self.assertTrue(self.latch.is_paused())
