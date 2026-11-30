"""Synthetic multi-event expiry retains crash recovery without per-item chain scans."""

import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.binding import reconcile_bound
from personalcontext.ingest.deletion.expire_batch import expire_batch
from personalcontext.ingest.deletion.store import load_store, replace_anchor


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class MultiExpiryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def prepare_two(self, root):
        await self.setup_journal_and_events(root)
        await self.writer.submit(lambda c: c.execute("UPDATE events SET expires_at=2000"))

    async def test_two_expirations_share_one_verified_chain_before_reconciliation(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.prepare_two(root)
            with patch("personalcontext.ingest.deletion.store._load_locked", side_effect=AssertionError("repeated scan")):
                self.assertEqual(await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=2000)), 2)
            self.assertEqual(await self.counts(), (0, 0))
            self.assertEqual(len(load_store(root)[0]), 2)

    async def test_failure_on_second_checkpoint_recovers_both_before_deletion(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.prepare_two(root)
            calls = 0

            def fail_second(*args):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("synthetic checkpoint failure")
                return replace_anchor(*args)

            with (patch("personalcontext.ingest.deletion.store.replace_anchor", side_effect=fail_second),
                  self.assertRaises(OSError)):
                await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=2000))
            self.assertEqual(await self.counts(), (2, 2))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(len(load_store(root)[0]), 2)
            self.assertEqual(await self.writer.submit(partial(reconcile_bound, root=root)), 2)
            self.assertEqual(await self.counts(), (0, 0))

    async def test_journal_corruption_between_markers_blocks_database_deletion(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.prepare_two(root)
            calls = 0

            def corrupt_after_first(*args):
                nonlocal calls
                calls += 1
                replace_anchor(*args)
                if calls == 1:
                    with (root / "journal.bin").open("r+b") as journal:
                        journal.seek(-1, os.SEEK_END)
                        byte = journal.read(1)
                        journal.seek(-1, os.SEEK_END)
                        journal.write(bytes([byte[0] ^ 1]))

            with (patch("personalcontext.ingest.deletion.store.replace_anchor", side_effect=corrupt_after_first),
                  self.assertRaises(ValueError)):
                await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=2000))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (2, 2))
            with self.assertRaises(ValueError):
                load_store(root)
