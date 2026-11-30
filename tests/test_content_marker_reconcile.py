"""Content-only markers do not delete the parent event or its outbox."""

import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path

import test_web_visit_guards as fixture
from test_tls_file_acl import protect_fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.content_store import append_content_identity
from personalcontext.ingest.deletion.reconcile import reconcile_ledger
from personalcontext.ingest.deletion.store import (
    append_identity,
    initialize_store,
    load_store,
)


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ContentMarkerReconcileTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def test_content_only_preserves_event_full_marker_deletes_it(self):
        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            args = (root, self.event["event_id"], self.event["source_id"], self.event["source_event_key"])
            append_content_identity(*args, expected_generation=load_store(root)[1].generation.hex())
            self.assertEqual(await self.writer.submit(partial(reconcile_ledger, root=root)), 0)
            self.assertEqual(await self.counts(), (1, 1))
            append_identity(*args)
            self.assertEqual(await self.writer.submit(partial(reconcile_ledger, root=root)), 1)
            self.assertEqual(await self.counts(), (0, 0))
