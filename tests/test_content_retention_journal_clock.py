"""Synthetic content expiry checks clocks after protected journal I/O."""

import asyncio
import hashlib
import os
import sys
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.automatic import (
    automatic_expiry,
    run_automatic_expiry,
)
from personalcontext.ingest.deletion.content_expire_markers import _load_locked
from personalcontext.ingest.deletion.retention_clock import RetentionClockError
from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ContentRetentionJournalClockTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_clock_rollback_during_content_journal_read_leaves_content_and_no_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            first = await self.setup_journal_and_events(root)
            body = "Synthetic article"

            def seed(connection):
                connection.execute("UPDATE events SET expires_at=99999999")
                connection.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (first["event_id"],))
                connection.execute("INSERT INTO contents(event_id,body,body_hash,received_at,expires_at,policy_version) "
                    "VALUES (?,?,?,?,?,?)", (first["event_id"], body, hashlib.sha256(body.encode()).digest(), 1016, 2000, 3))

            await self.writer.submit(seed)
            wall, mono = [1999], [1000]
            entered, release = threading.Event(), threading.Event()

            def delayed(*args, **kwargs):
                result = _load_locked(*args, **kwargs)
                entered.set()
                if not release.wait(5):
                    raise RuntimeError("synthetic test timed out")
                return result

            with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=lambda: wall[0]),
                  patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: mono[0])):
                self.assertEqual(await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=1999)), 0)
                wall[0], mono[0] = 2059, 1060
                with patch("personalcontext.ingest.deletion.content_expire_markers._load_locked", side_effect=delayed):
                    operation = asyncio.create_task(run_automatic_expiry(self.writer, root=root, latch=self.latch))
                    try:
                        self.assertTrue(await asyncio.to_thread(entered.wait, 3))
                        wall[0], mono[0] = 1999, 1061
                    finally:
                        release.set()
                    with self.assertRaises(RetentionClockError):
                        await operation
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(await self.writer.submit(lambda c: c.execute("SELECT count(*) FROM contents").fetchone()[0]), 1)
            self.assertEqual(len(load_store(root)[0]), 0)
