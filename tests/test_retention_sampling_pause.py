"""A stalled clock sample fails closed before scheduled expiry."""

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
from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionSamplingPauseTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_stalled_wall_read_pauses_without_marking_events(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            mono = [1000]
            with patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: mono[0]):
                self.assertEqual(await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=1999)), 0)
                mono[0] = 1060

                def stalled_wall():
                    mono[0] += 2
                    return 2059

                with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=stalled_wall),
                      self.assertRaises(RetentionClockError)):
                    await run_automatic_expiry(self.writer, root=root, latch=self.latch)
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(len(load_store(root)[0]), 0)
