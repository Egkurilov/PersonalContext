"""Synthetic owner retries reuse the durable content-only marker."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_content_owner_delete as fixture

from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ContentCapacityRecoveryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ContentOwnerDeleteTests.asyncSetUp
    asyncTearDown = fixture.ContentOwnerDeleteTests.asyncTearDown
    prepare = fixture.ContentOwnerDeleteTests.prepare
    submit = fixture.ContentOwnerDeleteTests.submit
    counts = fixture.ContentOwnerDeleteTests.counts
    setup_journal_and_events = fixture.ContentOwnerDeleteTests.setup_journal_and_events
    insert_content = fixture.ContentOwnerDeleteTests.insert_content
    operation = fixture.ContentOwnerDeleteTests.operation

    async def test_owner_content_retry_reuses_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            await self.insert_content(event)
            with (patch("personalcontext.ingest.deletion.content_delete._reconcile_locked", side_effect=OSError("synthetic")),
                  self.assertRaises(OSError)):
                await self.writer.submit(self.operation(root, event))
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertTrue(await self.writer.submit(self.operation(root, event)))
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(await self.writer.submit(lambda db: db.execute("SELECT count(*) FROM contents").fetchone()), (0,))
