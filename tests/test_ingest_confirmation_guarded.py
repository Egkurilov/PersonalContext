"""Synthetic confirmation must be journal-protected and never insert."""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
import uuid
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_web_visit_guards as fixture
from test_tls_file_acl import protect_fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch
from personalcontext.ingest.deletion.store import append_identity, initialize_store
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestConfirmationGuardedTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    counts = fixture.WebVisitGuardTests.counts

    async def send(self, root, events, *, confirm=False, device=None):
        device = device or self.devices[0]
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        return await submit_journal_guarded_batch(self.writer, self.latch, device.token, device.device_id,
            json.dumps(events).encode(), context, root=root, clock=lambda: datetime.fromtimestamp(1016, UTC),
            _confirm_only=confirm)

    async def test_exact_duplicate_only_and_tombstone_remains_unknown(self):
        await self.prepare()
        event = synthetic_event(self.devices[0].device_id, self.source)
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                             csrf=self.owner.csrf, now=1015)))
            missing = event | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-missing"}
            self.assertEqual(await self.send(root, [event, missing], confirm=True), ["rejected", "rejected"])
            self.assertEqual(await self.counts(), (0, 0))
            self.assertEqual(await self.send(root, [event]), ["accepted"])
            conflict = event | {"payload": event["payload"] | {"title": "Synthetic other"}}
            self.assertEqual(await self.send(root, [event, missing, conflict], confirm=True),
                             ["duplicate", "rejected", "rejected"])
            self.assertEqual(await self.send(root, [event], confirm=True, device=self.devices[1]), ["rejected"])
            def unexpected_write(connection, *_args, **_kwargs):
                connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES ('synthetic','test','pending')")
                return "duplicate"
            with (patch("personalcontext.ingest.visit.batch._record", side_effect=unexpected_write),
                  self.assertRaises(sqlite3.OperationalError)):
                await self.send(root, [event], confirm=True)
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (1, 1))
            self.assertEqual(await self.writer.submit(lambda c: c.execute("PRAGMA query_only").fetchone()), (0,))
            self.assertTrue(self.latch.drain())
            self.assertTrue(self.latch.resume_if_unchanged(self.latch.generation()))
            append_identity(root, event["event_id"], event["source_id"], event["source_event_key"])
            self.assertEqual(await self.send(root, [event], confirm=True), ["rejected"])
            self.assertEqual(await self.counts(), (1, 1))
