"""Owner deletion of synthetic content must survive journal recovery."""

import hashlib
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.binding import reconcile_bound
from personalcontext.ingest.deletion.content_delete import delete_content_one
from personalcontext.ingest.deletion.content_store import append_content_identity
from personalcontext.ingest.deletion.reconcile import reconcile_ledger
from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ContentOwnerDeleteTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def insert_content(self, event):
        body = "Synthetic article"
        def insert(db):
            db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (event,))
            db.execute("INSERT INTO contents SELECT event_id,?,?,received_at,expires_at,policy_version "
                       "FROM events WHERE event_id=?", (body, hashlib.sha256(body.encode()).digest(), event))
        await self.writer.submit(insert)

    def operation(self, root, event, csrf=None):
        return partial(delete_content_one, root=root, latch=self.latch, token=self.owner.token,
                       csrf=self.owner.csrf if csrf is None else csrf, event_id=event, now=1017, clock=lambda: 1017)

    async def test_owner_removes_content_and_snapshot_reconciles(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            await self.insert_content(event)
            snapshot = Path(directory) / "snapshot.db"
            with closing(sqlite3.connect(self.path)) as source, closing(sqlite3.connect(snapshot)) as target:
                source.backup(target)
            self.assertTrue(await self.writer.submit(self.operation(root, event)))
            self.assertEqual(await self.counts(), (2, 2))
            self.assertEqual(await self.writer.submit(lambda db: db.execute("SELECT count(*) FROM contents").fetchone()), (0,))
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertTrue(self.latch.is_paused())
            audit = await self.writer.submit(lambda db: db.execute(
                "SELECT event_type,actor,status FROM security_audit WHERE event_type='event_delete'").fetchall())
            self.assertEqual(audit, [("event_delete", "owner", "success")])
            with closing(sqlite3.connect(snapshot)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                self.assertEqual(reconcile_ledger(db, root=root), 0)
                self.assertEqual(db.execute("SELECT count(*) FROM contents").fetchone(), (0,))
                self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone(), (2,))

    async def test_invalid_owner_and_running_job_append_nothing(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            await self.insert_content(event)
            self.assertFalse(await self.writer.submit(self.operation(root, event, csrf="invalid")))
            self.assertFalse(self.latch.is_paused())
            await self.writer.submit(lambda db: db.execute("UPDATE jobs SET status='running'"))
            self.assertFalse(await self.writer.submit(self.operation(root, event)))
            self.assertEqual(len(load_store(root)[0]), 0)
            self.assertEqual(await self.writer.submit(lambda db: db.execute("SELECT count(*) FROM contents").fetchone()), (1,))

    async def test_reconcile_failure_keeps_marker_and_recovery_pause(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            await self.insert_content(event)
            with (patch("personalcontext.ingest.deletion.content_delete._reconcile_locked", side_effect=OSError("synthetic")),
                  self.assertRaises(OSError)):
                await self.writer.submit(self.operation(root, event))
            self.assertTrue(self.latch.is_paused())
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertEqual(await self.writer.submit(partial(reconcile_bound, root=root)), 0)
            self.assertEqual(await self.writer.submit(lambda db: db.execute("SELECT count(*) FROM contents").fetchone()), (0,))

    async def test_marked_content_cannot_reconcile_while_job_running(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            await self.insert_content(event)
            generation = load_store(root)[1].generation.hex()
            source, source_key = await self.writer.submit(lambda db: db.execute(
                "SELECT source_id,source_event_key FROM events WHERE event_id=?", (event,)).fetchone())
            append_content_identity(root, event, source, source_key, expected_generation=generation)
            await self.writer.submit(lambda db: db.execute("UPDATE jobs SET status='running'"))
            with self.assertRaises(ValueError):
                await self.writer.submit(partial(reconcile_bound, root=root))
            self.assertEqual(await self.writer.submit(lambda db: db.execute("SELECT count(*) FROM contents").fetchone()), (1,))

    async def test_audit_failure_rolls_back_delete_but_preserves_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            await self.insert_content(event)
            with (patch("personalcontext.ingest.deletion.reconcile.record_audit", side_effect=RuntimeError("synthetic")),
                  self.assertRaises(RuntimeError)):
                await self.writer.submit(self.operation(root, event))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertEqual(await self.writer.submit(lambda db: db.execute("SELECT count(*) FROM contents").fetchone()), (1,))
            self.assertEqual(await self.writer.submit(partial(reconcile_bound, root=root)), 0)
            self.assertEqual(await self.writer.submit(lambda db: db.execute("SELECT count(*) FROM contents").fetchone()), (0,))
