"""A retry after marker persistence must not consume another marker."""

import hashlib
import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.delete_one import delete_one
from personalcontext.ingest.deletion.expire_batch import expire_batch
from personalcontext.ingest.deletion.store import append_identity, load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionCapacityRecoveryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_store_reuses_only_complete_identity_coverage(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = await self.setup_journal_and_events(root)
            append_identity(root, event["event_id"], event["source_id"], event["source_event_key"])
            append_identity(root, event["event_id"], event["source_id"], event["source_event_key"])
            self.assertEqual(len(load_store(root)[0]), 1)
            append_identity(root, event["event_id"], event["source_id"], "different-key")
            self.assertEqual(len(load_store(root)[0]), 2)

    async def test_retention_retry_reuses_durable_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            operation = partial(expire_batch, root=root, latch=self.latch, now=2000)
            with (patch("personalcontext.ingest.deletion.expire_batch._reconcile_locked", side_effect=OSError("synthetic")),
                  self.assertRaises(OSError)):
                await self.writer.submit(operation)
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertEqual(await self.writer.submit(operation), 1)
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertEqual(await self.counts(), (1, 1))

    async def test_owner_event_retry_reuses_durable_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            operation = partial(delete_one, root=root, latch=self.latch, token=self.owner.token, csrf=self.owner.csrf,
                                event_id=event, now=1017, clock=lambda: 1017)
            with (patch("personalcontext.ingest.deletion.delete_one._reconcile_locked", side_effect=OSError("synthetic")),
                  self.assertRaises(OSError)):
                await self.writer.submit(operation)
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertTrue(await self.writer.submit(operation))
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertEqual(await self.counts(), (1, 1))

    async def test_content_retention_retry_reuses_durable_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            body = "Synthetic article"
            def insert(db):
                db.execute("UPDATE events SET consent_scope='text',expires_at=99999999 WHERE event_id=?", (event,))
                db.execute("INSERT INTO contents SELECT event_id,?,?,received_at,1900,policy_version "
                           "FROM events WHERE event_id=?", (body, hashlib.sha256(body.encode()).digest(), event))
            await self.writer.submit(insert)
            operation = partial(expire_batch, root=root, latch=self.latch, now=2000)
            with (patch("personalcontext.ingest.deletion.expire_batch._reconcile_locked", side_effect=OSError("synthetic")),
                  self.assertRaises(OSError)):
                await self.writer.submit(operation)
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertEqual(await self.writer.submit(operation), 1)
            self.assertEqual(len(load_store(root)[0]), 1)
            self.assertEqual(await self.counts(), (2, 2))
