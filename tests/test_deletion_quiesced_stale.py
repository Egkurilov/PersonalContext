"""An expired but still running lease cannot be hidden from owner deletion."""

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_deletion_quiesced as fixture
from test_tls_file_acl import protect_fixture

from personalcontext.ingest.deletion.quiesced import delete_quiesced
from personalcontext.ingest.deletion.store import initialize_store, load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class StaleDeletionTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.DeletionQuiescedTests.asyncSetUp
    asyncTearDown = fixture.DeletionQuiescedTests.asyncTearDown
    prepare = fixture.DeletionQuiescedTests.prepare
    submit = fixture.DeletionQuiescedTests.submit
    counts = fixture.DeletionQuiescedTests.counts
    configure = fixture.DeletionQuiescedTests.configure

    async def test_expired_lease_blocks_marker_even_after_handler_returns(self):
        started, release = asyncio.Event(), asyncio.Event()
        clock = [1016.0]

        async def handler(_key):
            started.set()
            await release.wait()

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            with patch("personalcontext.jobs.repository.time", SimpleNamespace(time=lambda: clock[0])):
                await self.configure(root, handler)
                await asyncio.wait_for(started.wait(), 2)
                clock[0] = 1077.0
                deleting = asyncio.create_task(delete_quiesced(self.scheduler, self.latch, root=root,
                    token=self.owner.token, csrf=self.owner.csrf, event_id=self.event["event_id"], clock=lambda: 1017))
                try:
                    await asyncio.wait_for(self.scheduler.stopping.wait(), 2)
                finally:
                    release.set()
                self.assertFalse(await deleting)
                self.assertEqual((await self.counts(), len(load_store(root)[0])), ((1, 1), 0))
                self.assertTrue(self.latch.is_paused())
