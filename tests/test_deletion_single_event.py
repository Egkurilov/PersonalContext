"""Synthetic owner deletion persists a marker before removing the ledger row."""

import json
import os
import sys
import tempfile
import unittest
import uuid
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.binding import bind_journal, reconcile_bound
from personalcontext.ingest.deletion.delete_one import delete_one
from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch
from personalcontext.ingest.deletion.store import initialize_store, load_store
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeleteOneTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def test_owner_deletes_event_and_prevents_replay(self):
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
            operation = partial(delete_one, root=root, latch=self.latch, token=self.owner.token,
                                csrf=self.owner.csrf, event_id=self.event["event_id"], now=1017, clock=lambda: 1017)
            self.assertTrue(await self.writer.submit(operation))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (0, 0))
            audit = await self.writer.submit(lambda c: c.execute(
                "SELECT event_type,actor,status FROM security_audit WHERE event_type='event_delete'").fetchall())
            self.assertEqual(audit, [("event_delete", "owner", "success")])
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertTrue(self.latch.resume_if_unchanged(self.latch.generation()))
            context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
            other_id = {**self.event, "event_id": str(uuid.uuid4())}
            result = await submit_journal_guarded_batch(self.writer, self.latch, self.devices[0].token,
                self.devices[0].device_id, json.dumps([self.event, other_id]).encode(), context,
                root=root, clock=lambda: datetime.fromtimestamp(1018, UTC))
            self.assertEqual(result, ["rejected", "rejected"])
            self.assertEqual(await self.counts(), (0, 0))

    async def test_unauthorized_and_running_job_do_not_append_marker(self):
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
                                csrf="invalid", event_id=self.event["event_id"], now=1017, clock=lambda: 1017)
            self.assertFalse(await self.writer.submit(operation))
            self.assertFalse(self.latch.is_paused())
            await self.writer.submit(lambda c: c.execute("UPDATE jobs SET status='running'"))
            operation = partial(delete_one, root=root, latch=self.latch, token=self.owner.token,
                                csrf=self.owner.csrf, event_id=self.event["event_id"], now=1017, clock=lambda: 1017)
            self.assertFalse(await self.writer.submit(operation))
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((1, 1), 0))

    async def test_failure_after_marker_blocks_resume_until_reconciled(self):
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
            with (patch("personalcontext.ingest.deletion.delete_one._reconcile_locked", side_effect=OSError("synthetic")),
                  self.assertRaises(OSError)):
                await self.writer.submit(operation)
            self.assertTrue(self.latch.is_paused())
            self.assertEqual((await self.counts(), len(load_store(root)[0])), ((1, 1), 1))
            recovery = self.latch.generation()
            self.assertTrue(self.latch.drain())
            self.assertFalse(self.latch.resume_if_unchanged(recovery))
            self.assertEqual(await self.writer.submit(partial(reconcile_bound, root=root)), 1)
            self.assertEqual(await self.counts(), (0, 0))
            audit = await self.writer.submit(lambda c: c.execute(
                "SELECT event_type,actor,status FROM security_audit WHERE event_type='deletion_recovery'").fetchall())
            self.assertEqual(audit, [("deletion_recovery", "system", "success")])
            self.assertTrue(self.latch.recovery_completed(recovery))
            self.assertTrue(self.latch.resume_if_unchanged(recovery))
