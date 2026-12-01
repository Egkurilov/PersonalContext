"""A changed content count cannot pass the protected marker transaction."""

import hashlib
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_web_visit_guards as fixture
from test_tls_file_acl import protect_fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.delete_one import delete_one
from personalcontext.ingest.deletion.store import initialize_store, load_store
from personalcontext.ingest.deletion.store_guard import protected_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ConfirmedDeletionRaceTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def test_content_added_between_checks_cannot_append_marker(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            root.mkdir()
            protect_fixture(root.parent, root)
            initialize_store(root)
            self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                             csrf=self.owner.csrf, now=1011)))
            await self.prepare()
            self.event = synthetic_event(self.devices[0].device_id, self.source)
            self.assertEqual(await self.submit(), "accepted")
            event_id, body = self.event["event_id"], "Synthetic late content"

            @contextmanager
            def change_before_guard(path):
                with closing(sqlite3.connect(self.path)) as db, db:
                    db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (event_id,))
                    db.execute("INSERT INTO contents SELECT event_id,?,?,received_at,received_at+1000,policy_version "
                               "FROM events WHERE event_id=?", (body, hashlib.sha256(body.encode()).digest(), event_id))
                with protected_store(path):
                    yield

            operation = partial(delete_one, root=root, latch=self.latch, token=self.owner.token, csrf=self.owner.csrf,
                                event_id=event_id, now=1017, clock=lambda: 1017, expected_content=0)
            with patch("personalcontext.ingest.deletion.delete_one.protected_store", side_effect=change_before_guard):
                self.assertFalse(await self.writer.submit(operation))
            self.assertEqual(len(load_store(root)[0]), 0)
            self.assertEqual(await self.counts(), (1, 1))
            self.assertTrue(self.latch.is_paused())
