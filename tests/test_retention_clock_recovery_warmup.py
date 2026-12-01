"""A recovered clock still needs a full monotonic warmup before expiry."""

import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

from test_retention_clock_recovery import RetentionClockRecoveryTests

from personalcontext.ingest.deletion.automatic import automatic_expiry


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RecoveryWarmupTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = RetentionClockRecoveryTests.asyncSetUp
    asyncTearDown = RetentionClockRecoveryTests.asyncTearDown
    prepare = RetentionClockRecoveryTests.prepare
    submit = RetentionClockRecoveryTests.submit
    counts = RetentionClockRecoveryTests.counts
    setup_journal_and_events = RetentionClockRecoveryTests.setup_journal_and_events
    setup_clock = RetentionClockRecoveryTests.setup_clock
    recover = RetentionClockRecoveryTests.recover

    async def test_warmup_precedes_expiry(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "deletion"
            await self.setup_clock(root)
            self.assertEqual(await self.recover(root), "ok")
            with patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=[64, 65, 65]):
                async def run(now):
                    return await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=now))
                self.assertEqual(await run(2069), 0)
                self.assertEqual(await self.counts(), (2, 2))
                self.assertEqual(await run(2070), 1)
            self.assertEqual(await self.counts(), (1, 1))
            self.assertTrue(self.latch.is_paused())
