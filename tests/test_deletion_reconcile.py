"""Reconcile a synthetic event ledger with the protected deletion journal."""

import os
import sqlite3
import sys
import tempfile
import unittest
import uuid
from functools import partial
from pathlib import Path

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.reconcile import reconcile_ledger
from personalcontext.ingest.deletion.store import append_identity, initialize_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionReconcileTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def test_reconcile_removes_only_marked_event_and_outbox(self):
        from test_tls_file_acl import protect_fixture

        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        marked = self.event
        self.event = {**marked, "event_id": str(uuid.uuid4()), "source_event_key": "synthetic-second"}
        self.assertEqual(await self.submit(), "accepted")
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            append_identity(root, str(uuid.uuid4()), marked["source_id"], marked["source_event_key"])
            self.assertEqual(await self.writer.submit(partial(reconcile_ledger, root=root)), 1)
            self.assertEqual(await self.counts(), (1, 1))
            self.assertEqual(await self.writer.submit(partial(reconcile_ledger, root=root)), 0)

    async def test_active_job_and_sqlite_failure_leave_event_and_outbox(self):
        from test_tls_file_acl import protect_fixture

        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            append_identity(root, self.event["event_id"], self.event["source_id"], self.event["source_event_key"])
            await self.writer.submit(lambda c: c.execute("UPDATE jobs SET status='running'"))
            with self.assertRaises(ValueError):
                await self.writer.submit(partial(reconcile_ledger, root=root))
            self.assertEqual(await self.counts(), (1, 1))
            await self.writer.submit(lambda c: c.execute("UPDATE jobs SET status='pending'"))
            await self.writer.submit(lambda c: c.execute(
                "CREATE TRIGGER synthetic_delete_failure BEFORE DELETE ON jobs BEGIN SELECT RAISE(ABORT,'failure'); END"))
            with self.assertRaises(sqlite3.IntegrityError):
                await self.writer.submit(partial(reconcile_ledger, root=root))
            self.assertEqual(await self.counts(), (1, 1))

    async def test_unknown_schema_and_missing_journal_fail_closed(self):
        from test_tls_file_acl import protect_fixture

        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            append_identity(root, self.event["event_id"], self.event["source_id"], "different-key")
            await self.writer.submit(lambda c: c.execute("UPDATE alembic_version SET version_num='9999'"))
            with self.assertRaises(ValueError):
                await self.writer.submit(partial(reconcile_ledger, root=root))
            self.assertEqual(await self.counts(), (1, 1))
            await self.writer.submit(lambda c: c.execute("UPDATE alembic_version SET version_num='0018'"))
            (root / "journal.bin").unlink()
            with self.assertRaises(ValueError):
                await self.writer.submit(partial(reconcile_ledger, root=root))
            self.assertEqual(await self.counts(), (1, 1))

    async def test_event_id_match_does_not_depend_on_source_key(self):
        from test_tls_file_acl import protect_fixture

        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            append_identity(root, self.event["event_id"], self.event["source_id"], "different-key")
            self.assertEqual(await self.writer.submit(partial(reconcile_ledger, root=root)), 1)
            self.assertEqual(await self.counts(), (0, 0))
