"""A foreign journal cannot be modified or authorize a deletion."""

import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.delete_one import delete_one
from personalcontext.ingest.deletion.store import initialize_store, load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ForeignDeletionTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def test_foreign_journal_remains_unchanged_and_resume_is_blocked(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent = Path(directory)
            root, foreign = parent / "journal", parent / "foreign"
            root.mkdir()
            foreign.mkdir()
            protect_fixture(parent, root, foreign)
            initialize_store(root)
            initialize_store(foreign)
            self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                             csrf=self.owner.csrf, now=1011)))
            await self.prepare()
            self.event = synthetic_event(self.devices[0].device_id, self.source)
            self.assertEqual(await self.submit(), "accepted")
            before = load_store(foreign)
            operation = partial(delete_one, root=foreign, latch=self.latch, token=self.owner.token,
                                csrf=self.owner.csrf, event_id=self.event["event_id"], now=1017, clock=lambda: 1017)
            with self.assertRaises(ValueError):
                await self.writer.submit(operation)
            self.assertEqual(load_store(foreign), before)
            self.assertEqual(await self.counts(), (1, 1))
            self.assertTrue(self.latch.drain())
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
