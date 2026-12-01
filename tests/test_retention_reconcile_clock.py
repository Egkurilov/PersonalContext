"""Synthetic rollback after durable markers leaves reconciliation pending."""

import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.automatic import (
    automatic_expiry,
    run_automatic_expiry,
)
from personalcontext.ingest.deletion.retention_clock import RetentionClockError
from personalcontext.ingest.deletion.snapshot_async import reconcile_snapshot
from personalcontext.ingest.deletion.snapshot_commit import token_unchanged
from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionReconcileClockTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_observed_rollback_after_marker_stops_database_reconciliation(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            wall, mono = [1999], [1000]

            async def delayed(*args, **kwargs):
                wall[0], mono[0] = 1999, 1061
                return await reconcile_snapshot(*args, **kwargs)

            with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=lambda: wall[0]),
                  patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: mono[0])):
                self.assertEqual(await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=1999)), 0)
                wall[0], mono[0] = 2059, 1060
                with (patch("personalcontext.ingest.deletion.automatic.reconcile_snapshot", side_effect=delayed),
                      self.assertRaises(RetentionClockError)):
                    await run_automatic_expiry(self.writer, root=root, latch=self.latch)
            self.assertTrue(self.latch.is_paused())
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(len(load_store(root)[0]), 1)

    async def test_rollback_during_commit_rechecks_before_deleting(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            wall, mono = [1999], [1000]

            def changed(*args, **kwargs):
                result = token_unchanged(*args, **kwargs)
                wall[0], mono[0] = 1999, 1061
                return result

            with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=lambda: wall[0]),
                  patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: mono[0])):
                self.assertEqual(await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=1999)), 0)
                wall[0], mono[0] = 2059, 1060
                with (patch("personalcontext.ingest.deletion.snapshot_commit.token_unchanged", side_effect=changed),
                      self.assertRaises(RetentionClockError)):
                    await run_automatic_expiry(self.writer, root=root, latch=self.latch)
            self.assertTrue(self.latch.is_paused())
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(len(load_store(root)[0]), 1)
