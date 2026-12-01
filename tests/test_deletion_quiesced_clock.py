"""Owner deletion refreshes its clock after quiescing active work."""

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

import test_deletion_quiesced as fixture
from test_tls_file_acl import protect_fixture

from personalcontext.ingest.deletion.quiesced import delete_quiesced
from personalcontext.ingest.deletion.store import initialize_store, load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class EventQuiescedClockTests(unittest.IsolatedAsyncioTestCase):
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
            times = iter((1017, 1017, 4000))
            deletion = asyncio.create_task(delete_quiesced(self.scheduler, self.latch, root=root,
                token=self.owner.token, csrf=self.owner.csrf, event_id=self.event["event_id"], clock=lambda: next(times)))
            try:
                await asyncio.wait_for(self.scheduler.stopping.wait(), 2)
            finally:
                release.set()
            self.assertFalse(await asyncio.wait_for(deletion, 5))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(len(load_store(root)[0]), 0)
            self.assertEqual(await self.counts(), (1, 1))
