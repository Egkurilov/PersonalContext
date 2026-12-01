"""The journal cannot change between a guarded decision and SQLite commit."""

import asyncio
import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.browser.ledger.record import _record_browser
from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch
from personalcontext.ingest.deletion.reconcile import reconcile_ledger
from personalcontext.ingest.deletion.store import append_identity, initialize_store
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionGuardRaceTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    counts = fixture.WebVisitGuardTests.counts

    async def test_append_conflicts_until_guarded_commit_finishes(self):
        from test_tls_file_acl import protect_fixture

        await self.prepare()
        event = synthetic_event(self.devices[0].device_id, self.source)
        device = self.devices[0]
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        entered, release = threading.Event(), threading.Event()

        def wait_before_record(*args, **kwargs):
            entered.set()
            release.wait(10)
            return _record_browser(*args, **kwargs)

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                             csrf=self.owner.csrf, now=1015)))
            with patch("personalcontext.ingest.visit.batch._record", side_effect=wait_before_record):
                task = asyncio.create_task(submit_journal_guarded_batch(
                    self.writer, self.latch, device.token, device.device_id, json.dumps([event]).encode(), context,
                    root=root, clock=lambda: datetime.fromtimestamp(1016, UTC)))
                try:
                    self.assertTrue(await asyncio.to_thread(entered.wait, 5))
                    with self.assertRaises(ValueError):
                        await asyncio.to_thread(append_identity, root, event["event_id"], event["source_id"],
                                                event["source_event_key"])
                finally:
                    release.set()
                self.assertEqual(await task, ["accepted"])
            await asyncio.to_thread(append_identity, root, event["event_id"], event["source_id"], event["source_event_key"])
            self.assertEqual(await self.writer.submit(partial(reconcile_ledger, root=root)), 1)
            self.assertEqual(await self.counts(), (0, 0))
