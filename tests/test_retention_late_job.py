"""An active job appearing after a marker keeps scheduled retention paused."""

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.automatic import run_automatic_expiry
from personalcontext.ingest.deletion.snapshot_scan import scan_snapshot
from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionLateJobTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_unmarked_job_started_after_marker_stops_scheduled_pass(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            job = "event:" + self.event["event_id"]
            def scan(path, store, cancelled, generation):
                with closing(sqlite3.connect(path)) as connection:
                    connection.execute("UPDATE jobs SET status='running' WHERE idempotency_key=?", (job,))
                    connection.commit()
                return scan_snapshot(path, store, cancelled, generation)
            clock = [1999, 1000]
            with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=lambda: clock[0]),
                  patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: clock[1]),
                  patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan)):
                self.assertFalse(await run_automatic_expiry(self.writer, root=root, latch=self.latch))
                clock[:] = [2059, 1060]
                with self.assertRaises(ValueError):
                    await run_automatic_expiry(self.writer, root=root, latch=self.latch)
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
