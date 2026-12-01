"""A bound journal must not start with unverified durable work."""

import asyncio
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from functools import partial
from pathlib import Path

import test_web_visit_guards as fixture
from fastapi.testclient import TestClient
from test_web_visit_ledger import synthetic_event

from personalcontext.app import create_app
from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.store import append_identity, initialize_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionOrphanStartupTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def test_binding_refuses_existing_unattached_work(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            await self.writer.submit(lambda c: c.execute(
                "INSERT INTO jobs(idempotency_key,kind,status) VALUES ('synthetic-orphan','event.normalize.v1','pending')"))
            binding = partial(bind_journal, root=root, token=self.owner.token, csrf=self.owner.csrf, now=1011)
            self.assertFalse(await self.writer.submit(binding))
            count = await self.writer.submit(lambda c: c.execute(
                "SELECT count(*) FROM app_metadata WHERE key='deletion:journal_generation'").fetchone()[0])
            self.assertEqual(count, 0)
            await self.writer.submit(lambda c: c.execute("DELETE FROM jobs"))
            await self.writer.submit(lambda c: c.execute("CREATE TABLE synthetic_derived (value TEXT)"))
            self.assertFalse(await self.writer.submit(binding))

    async def test_startup_rejects_orphan_before_reconciling_marked_event(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            binding = partial(bind_journal, root=root, token=self.owner.token, csrf=self.owner.csrf, now=1011)
            self.assertTrue(await self.writer.submit(binding))
            await self.prepare()
            self.event = synthetic_event(self.devices[0].device_id, self.source)
            self.assertEqual(await self.submit(), "accepted")
            append_identity(root, self.event["event_id"], self.event["source_id"], self.event["source_event_key"])
            await self.writer.submit(lambda c: c.execute(
                "INSERT INTO jobs(idempotency_key,kind,status) VALUES ('synthetic-orphan','event.normalize.v1','pending')"))
            await self.writer.close()

            def start():
                with self.assertRaises(ValueError), TestClient(create_app(self.path, deletion_root=root)):
                    self.fail("Orphan job accepted")

            await asyncio.to_thread(start)
            with closing(sqlite3.connect(self.path)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 2)
                connection.execute("DELETE FROM jobs WHERE idempotency_key='synthetic-orphan'")
                connection.execute("UPDATE jobs SET kind='synthetic.unsupported.v1'")
                connection.commit()
            await asyncio.to_thread(start)
            with closing(sqlite3.connect(self.path)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
                connection.execute("UPDATE jobs SET kind='event.normalize.v1'")
                connection.execute("CREATE TABLE synthetic_derived (value TEXT)")
                connection.commit()
            await asyncio.to_thread(start)
            with closing(sqlite3.connect(self.path)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
