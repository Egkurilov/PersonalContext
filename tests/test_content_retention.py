"""Synthetic text expiry removes content while preserving event metadata."""

import hashlib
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
from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ContentRetentionTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_scheduled_expiry_preserves_parent_and_records_content_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            first = await self.setup_journal_and_events(root)
            body = "Synthetic article"

            def insert(connection):
                connection.execute("UPDATE events SET expires_at=99999999")
                connection.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (first["event_id"],))
                connection.execute("INSERT INTO contents(event_id,body,body_hash,received_at,expires_at,policy_version) "
                    "VALUES (?,?,?,?,?,?)", (first["event_id"], body, hashlib.sha256(body.encode()).digest(), 1016, 2000, 3))

            await self.writer.submit(insert)
            clock = [1999, 1000]
            with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=lambda: clock[0]),
                  patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: clock[1])):
                self.assertFalse(await run_automatic_expiry(self.writer, root=root, latch=self.latch))
                clock[:] = [2059, 1060]
                self.assertFalse(await run_automatic_expiry(self.writer, root=root, latch=self.latch))
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(await self.writer.submit(lambda c: c.execute("SELECT count(*) FROM contents").fetchone()[0]), 0)
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertTrue(self.latch.is_paused())

    async def test_running_job_defers_expired_content(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            first = await self.setup_journal_and_events(root)
            body = "Synthetic article"
            await self.writer.submit(lambda c: c.execute("UPDATE events SET expires_at=99999999"))
            await self.writer.submit(lambda c: c.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (first["event_id"],)))
            await self.writer.submit(lambda c: c.execute(
                "INSERT INTO contents(event_id,body,body_hash,received_at,expires_at,policy_version) VALUES (?,?,?,?,?,?)",
                (first["event_id"], body, hashlib.sha256(body.encode()).digest(), 1016, 2000, 3)))
            await self.writer.submit(lambda c: c.execute("UPDATE jobs SET status='running'"))
            with patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=[1000, 1060]):
                self.assertEqual(await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=2000)), 0)
                self.assertEqual(await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=2060)), 0)
            self.assertEqual(await self.writer.submit(lambda c: c.execute("SELECT count(*) FROM contents").fetchone()[0]), 1)
            self.assertEqual(len(load_store(root)[0]), 0)
