"""Synthetic changes during journal lock acquisition must prevent markers."""

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch

import test_content_owner_delete as fixture

from personalcontext.ingest.deletion.content_delete import delete_content_one
from personalcontext.ingest.deletion.delete_one import delete_one
from personalcontext.ingest.deletion.preview.fingerprint import fingerprint
from personalcontext.ingest.deletion.store import load_store
from personalcontext.ingest.deletion.store_guard import protected_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionSnapshotRaceTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ContentOwnerDeleteTests.asyncSetUp
    asyncTearDown = fixture.ContentOwnerDeleteTests.asyncTearDown
    prepare = fixture.ContentOwnerDeleteTests.prepare
    submit = fixture.ContentOwnerDeleteTests.submit
    counts = fixture.ContentOwnerDeleteTests.counts
    setup_journal_and_events = fixture.ContentOwnerDeleteTests.setup_journal_and_events
    insert_content = fixture.ContentOwnerDeleteTests.insert_content

    async def test_event_change_before_protected_transaction(self):
        await self.check_change("event")

    async def test_content_change_before_protected_transaction(self):
        await self.check_change("content")

    async def check_change(self, scope):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            event = (await self.setup_journal_and_events(root))["event_id"]
            await self.insert_content(event)
            expected = await self.writer.submit(lambda db: fingerprint(db, event))

            @contextmanager
            def mutate_before_lock(path):
                with closing(sqlite3.connect(self.path)) as db, db:
                    if scope == "event":
                        db.execute("UPDATE events SET payload_json=? WHERE event_id=?", ('{"synthetic":"new"}', event))
                    else:
                        db.execute("UPDATE contents SET body=? WHERE event_id=?", ("Synthetic changed", event))
                with protected_store(path):
                    yield

            module = "content_delete" if scope == "content" else "delete_one"
            operation = delete_content_one if scope == "content" else delete_one
            with patch(f"personalcontext.ingest.deletion.{module}.protected_store", side_effect=mutate_before_lock):
                result = await self.writer.submit(lambda db: operation(db, root=root, latch=self.latch,
                    token=self.owner.token, csrf=self.owner.csrf, event_id=event, now=1017, clock=lambda: 1017,
                    expected_fingerprint=expected))
            self.assertFalse(result)
            self.assertEqual(len(load_store(root)[0]), 0)
            self.assertEqual(await self.writer.submit(lambda db: db.execute(
                "SELECT count(*) FROM contents WHERE event_id=?", (event,)).fetchone()[0]), 1)
