"""Synthetic owner deletion waits for cooperative scheduler work to stop."""

import asyncio
import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.quiesced import delete_quiesced
from personalcontext.ingest.deletion.store import initialize_store, load_store
from personalcontext.jobs.scheduler import Scheduler


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionQuiescedTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def asyncTearDown(self):
        if getattr(self, "scheduler", None) is not None:
            await self.scheduler.stop()
        await fixture.WebVisitGuardTests.asyncTearDown(self)

    async def configure(self, root, handler):
        self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                         csrf=self.owner.csrf, now=1011)))
        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        await self.writer.close()
        self.scheduler = Scheduler(self.path, {"event.normalize.v1": handler}, poll_interval=0.01,
                                   on_storage_failure=self.latch.pause)
        self.writer = self.scheduler.writer
        await self.scheduler.start()

    async def test_valid_owner_stops_handler_then_deletes(self):
        from test_tls_file_acl import protect_fixture

        started, cancelled = asyncio.Event(), asyncio.Event()

        async def handler(_key):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            await self.configure(root, handler)
            await asyncio.wait_for(started.wait(), 2)
            self.assertFalse(await delete_quiesced(self.scheduler, self.latch, root=root, token=self.owner.token,
                                                   csrf="invalid", event_id=self.event["event_id"], clock=lambda: 1017))
            self.assertFalse(self.latch.is_paused())
            self.assertFalse(self.scheduler.stopping.is_set())
            self.assertTrue(await delete_quiesced(self.scheduler, self.latch, root=root, token=self.owner.token,
                                                  csrf=self.owner.csrf, event_id=self.event["event_id"], clock=lambda: 1017))
            self.assertTrue(cancelled.is_set())
            self.assertTrue(self.latch.is_paused())
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((0, 0), 1))

    async def test_slow_cancellation_blocks_deletion_and_preserves_marker(self):
        from test_tls_file_acl import protect_fixture

        started, release = asyncio.Event(), asyncio.Event()

        async def handler(_key):
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                await release.wait()

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            await self.configure(root, handler)
            await asyncio.wait_for(started.wait(), 2)
            try:
                self.assertFalse(await delete_quiesced(self.scheduler, self.latch, root=root, token=self.owner.token,
                    csrf=self.owner.csrf, event_id=self.event["event_id"], clock=lambda: 1017, timeout=0.1))
                self.assertTrue(self.latch.is_paused())
                self.assertTrue(self.latch.drain())
                self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
                self.assertEqual((await self.counts(), len(load_store(root)[0])), ((1, 1), 0))
            finally:
                release.set()
            self.assertTrue(await self.scheduler.quiesce(timeout=2))
