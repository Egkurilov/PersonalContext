"""Synthetic batches must not acknowledge or recreate marked events."""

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

from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch
from personalcontext.ingest.deletion.reconcile import reconcile_ledger
from personalcontext.ingest.deletion.store import append_identity, initialize_store
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionGuardedBatchTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    counts = fixture.WebVisitGuardTests.counts

    async def send(self, root, events):
        device = self.devices[0]
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        return await submit_journal_guarded_batch(self.writer, self.latch, device.token, device.device_id,
            json.dumps(events).encode(), context, root=root, clock=lambda: datetime.fromtimestamp(1016, UTC))

    async def test_marked_event_and_source_key_override_duplicate_and_new_event(self):
        from test_tls_file_acl import protect_fixture

        await self.prepare()
        event = synthetic_event(self.devices[0].device_id, self.source)
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                             csrf=self.owner.csrf, now=1015)))
            self.assertEqual(await self.send(root, [event]), ["accepted"])
            append_identity(root, event["event_id"], event["source_id"], event["source_event_key"])
            other_id = {**event, "event_id": str(uuid.uuid4())}
            other_key = {**event, "source_event_key": "other-key"}
            allowed = {**other_id, "source_event_key": "unrelated-key"}
            self.assertEqual(await self.send(root, [event, other_id, other_key, allowed]),
                             ["rejected", "rejected", "rejected", "accepted"])
            self.assertEqual(await self.writer.submit(partial(reconcile_ledger, root=root)), 1)
            self.assertEqual(await self.send(root, [event]), ["rejected"])
            self.assertEqual(await self.counts(), (1, 1))

    async def test_missing_journal_pauses_and_rejects_without_persisting(self):
        await self.prepare()
        event = synthetic_event(self.devices[0].device_id, self.source)
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory, self.assertRaises(RuntimeError):
            await self.send(Path(directory) / "missing", [event])
        self.assertTrue(self.latch.is_paused())
        self.assertEqual(await self.counts(), (0, 0))

    async def test_unbound_and_foreign_journals_fail_closed(self):
        from test_tls_file_acl import protect_fixture

        await self.prepare()
        event = synthetic_event(self.devices[0].device_id, self.source)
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
            with self.assertRaises(RuntimeError):
                await self.send(root, [event])
            self.assertTrue(self.latch.is_paused())
            self.assertTrue(self.latch.drain())
            self.assertTrue(self.latch.resume_if_unchanged(self.latch.generation()))
            self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                             csrf=self.owner.csrf, now=1015)))
            with self.assertRaises(RuntimeError):
                await self.send(other, [event])
            self.assertEqual((other / "checkpoint.dpapi").read_bytes(), foreign_anchor)
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (0, 0))
