"""The quiesced owner flow passes a fresh clock to its final authorization."""

import asyncio
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

import test_deletion_quiesced as fixture
from test_tls_file_acl import protect_fixture

from personalcontext.ingest.deletion.content_quiesced import delete_content_quiesced
from personalcontext.ingest.deletion.store import initialize_store, load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ContentQuiescedClockTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.DeletionQuiescedTests.asyncSetUp
    asyncTearDown = fixture.DeletionQuiescedTests.asyncTearDown
    prepare = fixture.DeletionQuiescedTests.prepare
    submit = fixture.DeletionQuiescedTests.submit
    counts = fixture.DeletionQuiescedTests.counts
    configure = fixture.DeletionQuiescedTests.configure

    async def test_session_expiring_after_quiescence_cannot_append_marker(self):
        started, release = asyncio.Event(), asyncio.Event()
        async def handler(_key):
            started.set()
            await release.wait()
            return True

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            root.mkdir()
            protect_fixture(root.parent, root)
            initialize_store(root)
            await self.configure(root, handler)
            await asyncio.wait_for(started.wait(), 2)
            event, body = self.event["event_id"], "Synthetic article"
            def insert(db):
                db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (event,))
                db.execute("INSERT INTO contents SELECT event_id,?,?,received_at,received_at+1000,policy_version "
                           "FROM events WHERE event_id=?", (body, hashlib.sha256(body.encode()).digest(), event))
            await self.writer.submit(insert)
            times = iter((1017, 1017, 4000))
            deletion = asyncio.create_task(delete_content_quiesced(self.scheduler, self.latch, root=root,
                token=self.owner.token, csrf=self.owner.csrf, event_id=event, clock=lambda: next(times)))
            try:
                await asyncio.wait_for(self.scheduler.stopping.wait(), 2)
            finally:
                release.set()
            self.assertFalse(await asyncio.wait_for(deletion, 5))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(len(load_store(root)[0]), 0)
            self.assertEqual(await self.writer.submit(lambda db: db.execute("SELECT count(*) FROM contents").fetchone()), (1,))
