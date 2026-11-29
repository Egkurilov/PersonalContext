"""Protected expiry uses only synthetic events and a private test journal."""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
import uuid
from contextlib import closing
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_web_visit_guards as fixture
from test_tls_file_acl import protect_fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.binding import bind_journal, reconcile_bound
from personalcontext.ingest.deletion.expire_batch import expire_batch
from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch
from personalcontext.ingest.deletion.reconcile import reconcile_ledger
from personalcontext.ingest.deletion.store import initialize_store, load_store
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ExpireBatchTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def setup_journal_and_events(self, root):
        root.mkdir()
        protect_fixture(root.parent, root)
        initialize_store(root)
        self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                         csrf=self.owner.csrf, now=1011)))
        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        first = self.event
        self.event = first | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-other"}
        self.assertEqual(await self.submit(), "accepted")
        await self.writer.submit(lambda c: c.execute("UPDATE events SET expires_at=2000 WHERE event_id=?",
                                                      (first["event_id"],)))
        return first

    async def test_expired_event_is_marked_removed_and_cannot_replay(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            first = await self.setup_journal_and_events(root)
            snapshot = Path(directory) / "synthetic-old.db"
            with closing(sqlite3.connect(self.path)) as source, closing(sqlite3.connect(snapshot)) as destination:
                source.backup(destination)
            self.assertEqual(await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=1999)), 0)
            self.assertFalse(self.latch.is_paused())
            self.assertEqual(await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=2000)), 1)
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (1, 1))
            self.assertEqual(len(load_store(root)[0]), 1)
            with closing(sqlite3.connect(snapshot)) as connection:
                connection.execute("PRAGMA foreign_keys=ON")
                self.assertEqual(reconcile_ledger(connection, root=root), 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
            self.assertTrue(self.latch.resume_if_unchanged(self.latch.generation()))
            context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
            result = await submit_journal_guarded_batch(self.writer, self.latch, self.devices[0].token,
                self.devices[0].device_id, json.dumps([first]).encode(), context, root=root,
                clock=lambda: datetime.fromtimestamp(1018, UTC))
            self.assertEqual(result, ["rejected"])

    async def test_running_job_blocks_without_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            await self.writer.submit(lambda c: c.execute("UPDATE jobs SET status='running'"))
            with self.assertRaises(RuntimeError):
                await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=2000))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(len(load_store(root)[0]), 0)

    async def test_invalid_clock_blocks_and_pauses(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            with self.assertRaises(ValueError):
                await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=-1))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(len(load_store(root)[0]), 0)

    async def test_interrupted_reconcile_remains_paused_until_recovery(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            with (patch("personalcontext.ingest.deletion.expire_batch._reconcile_locked", side_effect=OSError),
                  self.assertRaises(OSError)):
                await self.writer.submit(partial(expire_batch, root=root, latch=self.latch, now=2000))
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((2, 2), 1))
            generation = self.latch.generation()
            self.assertFalse(self.latch.resume_if_unchanged(generation))
            self.assertEqual(await self.writer.submit(partial(reconcile_bound, root=root)), 1)
            self.assertEqual(await self.counts(), (1, 1))
            self.assertTrue(self.latch.recovery_completed(generation))
