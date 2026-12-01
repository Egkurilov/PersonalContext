"""Cancellation while waiting must not publish a deletion marker."""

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
class DeletionCancellationTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.DeletionQuiescedTests.asyncSetUp
    asyncTearDown = fixture.DeletionQuiescedTests.asyncTearDown
    prepare = fixture.DeletionQuiescedTests.prepare
    submit = fixture.DeletionQuiescedTests.submit
    counts = fixture.DeletionQuiescedTests.counts
    configure = fixture.DeletionQuiescedTests.configure

    async def test_cancel_wait_preserves_event_and_retry_deletes_after_handler_finishes(self):
        started, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def handler(_key):
            started.set()
            await release.wait()
            finished.set()

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            root.mkdir()
            protect_fixture(root.parent, root)
            initialize_store(root)
            await self.configure(root, handler)
            await asyncio.wait_for(started.wait(), 2)
            operation = {"root": root, "token": self.owner.token, "csrf": self.owner.csrf,
                         "event_id": self.event["event_id"], "clock": lambda: 1017}
            deleting = asyncio.create_task(delete_quiesced(self.scheduler, self.latch, **operation))
            try:
                await asyncio.wait_for(self.scheduler.stopping.wait(), 2)
                deleting.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await deleting
                self.assertFalse(finished.is_set())
                self.assertTrue(self.latch.is_paused())
                self.assertTrue(self.latch.drain())
                self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
                self.assertEqual((await self.counts(), len(load_store(root)[0])), ((1, 1), 0))
            finally:
                release.set()
            await asyncio.wait_for(finished.wait(), 2)
            self.assertTrue(await delete_quiesced(self.scheduler, self.latch, **operation))
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((0, 0), 1))
            self.assertTrue(self.latch.is_paused())
            self.assertFalse(self.scheduler.task.done())
