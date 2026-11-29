"""Authorization is repeated after cooperative work has stopped."""

import asyncio
import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path

import test_deletion_quiesced as fixture

from personalcontext.auth.owner_sessions import revoke_session
from personalcontext.ingest.deletion.quiesced import delete_quiesced
from personalcontext.ingest.deletion.store import initialize_store, load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionQuiescedRevokeTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.DeletionQuiescedTests.asyncSetUp
    asyncTearDown = fixture.DeletionQuiescedTests.asyncTearDown
    prepare = fixture.DeletionQuiescedTests.prepare
    submit = fixture.DeletionQuiescedTests.submit
    counts = fixture.DeletionQuiescedTests.counts
    configure = fixture.DeletionQuiescedTests.configure

    async def test_logout_during_quiescence_prevents_marker(self):
        from test_tls_file_acl import protect_fixture

        started, cancelling, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def handler(_key):
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelling.set()
                await release.wait()

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            await self.configure(root, handler)
            await asyncio.wait_for(started.wait(), 2)
            task = asyncio.create_task(delete_quiesced(self.scheduler, self.latch, root=root, token=self.owner.token,
                                       csrf=self.owner.csrf, event_id=self.event["event_id"], clock=lambda: 1017))
            try:
                await asyncio.wait_for(cancelling.wait(), 2)
                self.assertTrue(await self.writer.submit(partial(revoke_session, token=self.owner.token)))
            finally:
                release.set()
            self.assertFalse(await asyncio.wait_for(task, 5))
            self.assertTrue(self.latch.is_paused())
            self.assertTrue(self.latch.drain())
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((1, 1), 0))
