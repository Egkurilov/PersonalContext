"""A status read may update its own clock while retention scans a snapshot."""

import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.ingest.deletion.snapshot_async import reconcile_snapshot
from personalcontext.ingest.deletion.snapshot_scan import scan_snapshot
from personalcontext.ingest.deletion.store import append_identity
from personalcontext.jobs.status_snapshot import scan as scan_status
from personalcontext.jobs.status_writer import status_completion


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionStatusCompletionTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_status_completion_clock_write_does_not_invalidate_ledger(self):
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
                gate = DeletionGate(root, self.latch)
                status = scan_status(path, self.owner.token, 1018, gate)
                if status is None:
                    snapshot.close()
                    raise RuntimeError("Synthetic status unavailable")
                result = self.writer.submit_future(partial(status_completion, token=self.owner.token,
                                                           gate=gate, snapshot=status)).result(5)
                if not isinstance(result, dict):
                    snapshot.close()
                    raise TypeError("Synthetic status failed")
                return snapshot
            with (patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan),
                  patch("personalcontext.jobs.status_writer._now", return_value=1018),
                  patch("personalcontext.jobs.status_counts.time.time", return_value=1018)):
                await reconcile_snapshot(self.writer, root=root, latch=self.latch, generation=generation,
                                         identities=(event["event_id"],), recovery=recovery)
            self.assertEqual(attempts[0], 1)
            self.assertEqual(await self.counts(), (1, 1))
            self.assertTrue(self.latch.is_paused())
