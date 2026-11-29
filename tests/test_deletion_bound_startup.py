"""A bound profile reconciles its journal before application readiness."""

import asyncio
import os
import sqlite3
import sys
import tempfile
import unittest
import uuid
from contextlib import closing
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_web_visit_guards as fixture
from fastapi.testclient import TestClient
from test_web_visit_ledger import synthetic_event

from personalcontext.app import create_app
from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.store import append_identity, initialize_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class BoundJournalStartupTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def test_owner_binding_and_reconcile_before_ready(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            denied = partial(bind_journal, root=root, token=self.owner.token, csrf="invalid", now=1011)
            self.assertFalse(await self.writer.submit(denied))
            binding = partial(bind_journal, root=root, token=self.owner.token, csrf=self.owner.csrf, now=1011)
            self.assertTrue(await self.writer.submit(binding))
            self.assertFalse(await self.writer.submit(binding))
            audit = await self.writer.submit(lambda c: c.execute(
                "SELECT count(*) FROM security_audit WHERE event_type='policy_update' AND actor='owner'").fetchone()[0])
            self.assertEqual(audit, 1)
            await self.prepare()
            self.event = synthetic_event(self.devices[0].device_id, self.source)
            self.assertEqual(await self.submit(), "accepted")
            append_identity(root, self.event["event_id"], self.event["source_id"], self.event["source_event_key"])
            await self.writer.close()

            def run_app():
                with TestClient(create_app(self.path, deletion_root=root), base_url="http://127.0.0.1:17890",
                                client=("127.0.0.1", 1000)) as client:
                    self.assertEqual(client.get("/readyz").status_code, 200)
                    with closing(sqlite3.connect(self.path)) as connection:
                        self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
                        self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)

            await asyncio.to_thread(run_app)

    async def test_bound_profile_rejects_absent_or_different_journal(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root, other = Path(directory), Path(directory) / "journal", Path(directory) / "other"
            root.mkdir()
            other.mkdir()
            protect_fixture(parent, root, other)
            initialize_store(root)
            initialize_store(other)
            with patch("personalcontext.ingest.deletion.store.replace_anchor", side_effect=OSError("synthetic")), \
                    self.assertRaises(ValueError):
                append_identity(other, str(uuid.uuid4()), str(uuid.uuid4()), "synthetic-key")
            foreign_anchor = (other / "checkpoint.dpapi").read_bytes()
            binding = partial(bind_journal, root=root, token=self.owner.token, csrf=self.owner.csrf, now=1011)
            self.assertTrue(await self.writer.submit(binding))
            await self.writer.close()

            def reject(path):
                with self.assertRaises(ValueError), TestClient(create_app(self.path, deletion_root=path)):
                    self.fail("Invalid journal accepted")

            await asyncio.to_thread(reject, parent / "missing")
            await asyncio.to_thread(reject, other)
            self.assertEqual((other / "checkpoint.dpapi").read_bytes(), foreign_anchor)

    async def test_existing_events_cannot_be_bound_as_a_new_profile(self):
        from test_tls_file_acl import protect_fixture

        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            binding = partial(bind_journal, root=root, token=self.owner.token, csrf=self.owner.csrf, now=1016)
            self.assertFalse(await self.writer.submit(binding))
            self.assertEqual(await self.counts(), (1, 1))
