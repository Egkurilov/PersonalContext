"""Synthetic content deletion waits for in-flight scheduler work."""

import asyncio
import hashlib
import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path

import test_deletion_quiesced as fixture
from test_tls_file_acl import protect_fixture

from personalcontext.auth.owner_sessions import revoke_session
from personalcontext.ingest.deletion.content_quiesced import delete_content_quiesced
from personalcontext.ingest.deletion.store import initialize_store, load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ContentDeleteQuiescedTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.DeletionQuiescedTests.asyncSetUp
    asyncTearDown = fixture.DeletionQuiescedTests.asyncTearDown
    prepare = fixture.DeletionQuiescedTests.prepare
    submit = fixture.DeletionQuiescedTests.submit
    counts = fixture.DeletionQuiescedTests.counts
    configure = fixture.DeletionQuiescedTests.configure

    async def test_owner_waits_for_active_handler_and_preserves_event(self):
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
            event = self.event["event_id"]
            body = "Synthetic article"
            def insert(db):
                db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (event,))
                db.execute("INSERT INTO contents SELECT event_id,?,?,received_at,received_at+1000,policy_version "
                           "FROM events WHERE event_id=?", (body, hashlib.sha256(body.encode()).digest(), event))
            await self.writer.submit(insert)
            self.assertFalse(await delete_content_quiesced(self.scheduler, self.latch, root=root, token=self.owner.token,
                csrf="invalid", event_id=event, clock=lambda: 1017))
            deleting = asyncio.create_task(delete_content_quiesced(self.scheduler, self.latch, root=root, token=self.owner.token,
                csrf=self.owner.csrf, event_id=event, clock=lambda: 1017))
            try:
                await asyncio.wait_for(self.scheduler.stopping.wait(), 2)
                self.assertEqual(len(load_store(root)[0]), 0)
                release.set()
                self.assertTrue(await deleting)
                self.assertEqual(await self.counts(), (1, 1))
                self.assertEqual(await self.writer.submit(lambda db: db.execute("SELECT count(*) FROM contents").fetchone()), (0,))
                self.assertEqual(len(load_store(root)[0]), 1)
                self.assertTrue(self.latch.is_paused())
                self.assertFalse(self.scheduler.stopping.is_set())
                self.assertFalse(self.scheduler.task.done())
            finally:
                release.set()

    async def test_logout_while_waiting_does_not_append_marker(self):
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
            deleting = asyncio.create_task(delete_content_quiesced(self.scheduler, self.latch, root=root, token=self.owner.token,
                csrf=self.owner.csrf, event_id=event, clock=lambda: 1017))
            try:
                await asyncio.wait_for(self.scheduler.stopping.wait(), 2)
                self.assertTrue(await self.writer.submit(partial(revoke_session, token=self.owner.token)))
            finally:
                release.set()
            self.assertFalse(await asyncio.wait_for(deleting, 5))
            self.assertTrue(self.latch.is_paused())
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
            self.assertEqual(len(load_store(root)[0]), 0)
            self.assertEqual(await self.writer.submit(lambda db: db.execute("SELECT count(*) FROM contents").fetchone()), (1,))
