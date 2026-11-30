"""Audit failure must roll back SQLite deletion after the durable marker."""

import os
import sqlite3
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.binding import bind_journal, reconcile_bound
from personalcontext.ingest.deletion.delete_one import delete_one
from personalcontext.ingest.deletion.store import initialize_store, load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionAuditAtomicTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def test_audit_failure_rolls_back_and_recovery_is_audited(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                             csrf=self.owner.csrf, now=1011)))
            await self.prepare()
            self.event = synthetic_event(self.devices[0].device_id, self.source)
            self.assertEqual(await self.submit(), "accepted")
            operation = partial(delete_one, root=root, latch=self.latch, token=self.owner.token,
                                csrf=self.owner.csrf, event_id=self.event["event_id"], now=1017, clock=lambda: 1017)
            with (patch("personalcontext.ingest.deletion.reconcile.record_audit", side_effect=sqlite3.DatabaseError),
                  self.assertRaises(sqlite3.DatabaseError)):
                await self.writer.submit(operation)
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((1, 1), 1))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.writer.submit(partial(reconcile_bound, root=root)), 1)
            audit = await self.writer.submit(lambda c: c.execute(
                "SELECT event_type,actor FROM security_audit WHERE event_type IN ('event_delete','deletion_recovery')"
            ).fetchall())
            self.assertEqual(audit, [("deletion_recovery", "system")])
            columns, rows = await self.writer.submit(lambda c: (
                [row[1] for row in c.execute("PRAGMA table_info(security_audit)")],
                c.execute("SELECT * FROM security_audit").fetchall(),
            ))
            self.assertEqual(columns, ["id", "event_type", "actor", "status", "occurred_at", "correlation_id"])
            for value in (self.event["event_id"], self.event["source_id"], self.event["source_event_key"], self.owner.token):
                self.assertNotIn(value, repr(rows))
