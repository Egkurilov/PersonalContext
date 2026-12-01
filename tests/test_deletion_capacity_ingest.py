"""Synthetic ingestion reserves journal capacity without breaking retry."""

import asyncio
import hashlib
import os
import sys
import tempfile
import unittest
import uuid
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_guarded_batch as fixture
from test_tls_file_acl import protect_fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.store import append_identity, initialize_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionCapacityIngestTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.DeletionGuardedBatchTests.asyncSetUp
    asyncTearDown = fixture.DeletionGuardedBatchTests.asyncTearDown
    prepare = fixture.DeletionGuardedBatchTests.prepare
    counts = fixture.DeletionGuardedBatchTests.counts
    send = fixture.DeletionGuardedBatchTests.send

    async def setup_root(self, root):
        root.mkdir()
        protect_fixture(root.parent, root)
        initialize_store(root)
        await self.prepare()
        self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                         csrf=self.owner.csrf, now=1015)))

    def event(self, key):
        return synthetic_event(self.devices[0].device_id, self.source) | {
            "event_id": str(uuid.uuid4()), "source_event_key": key}

    async def test_full_capacity_rejects_new_events_but_acknowledges_duplicate_and_conflict(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_root(root)
            first, second, third = (self.event(f"synthetic-{index}") for index in range(3))
            conflict = first | {"payload": first["payload"] | {"title": "Synthetic other"}}
            with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 2):
                self.assertEqual(await self.send(root, [first, second, third, first, conflict]),
                                 ["accepted", "accepted", "rejected", "duplicate", "conflict"])
                self.assertEqual(await self.send(root, [first, third]), ["duplicate", "rejected"])
            self.assertEqual(await self.counts(), (2, 2))

    async def test_existing_marker_consumes_capacity(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_root(root)
            old = self.event("synthetic-old")
            append_identity(root, old["event_id"], old["source_id"], old["source_event_key"])
            first, second = self.event("synthetic-first"), self.event("synthetic-second")
            with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 2):
                self.assertEqual(await self.send(root, [first, second]), ["accepted", "rejected"])
            self.assertEqual(await self.counts(), (1, 1))

    async def test_concurrent_batches_cannot_overbook(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_root(root)
            batches = [[self.event(f"synthetic-{i}-{j}") for j in range(2)] for i in range(3)]
            with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 3):
                results = await asyncio.gather(*(self.send(root, batch) for batch in batches))
            self.assertEqual(sum(result.count("accepted") for result in results), 3)
            self.assertEqual(sum(result.count("rejected") for result in results), 3)
            self.assertEqual(await self.counts(), (3, 3))

    async def test_content_reserves_an_independent_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_root(root)
            first, second = self.event("synthetic-first"), self.event("synthetic-second")
            self.assertEqual(await self.send(root, [first]), ["accepted"])
            body = "Synthetic article"
            def insert(db):
                db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (first["event_id"],))
                db.execute("INSERT INTO contents SELECT event_id,?,?,received_at,received_at+1000,policy_version "
                           "FROM events WHERE event_id=?", (body, hashlib.sha256(body.encode()).digest(), first["event_id"]))
            await self.writer.submit(insert)
            with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 2):
                self.assertEqual(await self.send(root, [second]), ["rejected"])
            self.assertEqual(await self.counts(), (1, 1))

    async def test_unknown_table_blocks_protected_ingest_and_pauses(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_root(root)
            event = self.event("synthetic-first")
            await self.writer.submit(lambda db: db.execute("CREATE TABLE unexpected_data (value TEXT)"))
            with self.assertRaises(RuntimeError):
                await self.send(root, [event])
            self.assertEqual(await self.counts(), (0, 0))
            self.assertTrue(self.latch.is_paused())
