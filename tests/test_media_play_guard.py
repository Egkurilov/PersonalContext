"""Synthetic media jobs revalidate privacy, leases and deletion markers."""

import json
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_web_visit_guards as fixture
from test_tls_file_acl import protect_fixture
from test_web_active import active_event

from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch
from personalcontext.ingest.deletion.store import append_identity, initialize_store
from personalcontext.jobs import repository
from personalcontext.jobs.event_guard.commit import submit_guarded_event_commit
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class MediaPlayGuardTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare

    async def test_guard_rechecks_sanitized_metadata_and_tombstone(self):
        device = self.devices[0]
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                             csrf=self.owner.csrf, now=1011)))
            await self.prepare()
            active = active_event(device.device_id, self.source)
            event = active | {"kind": "media_play", "payload": active["payload"] | {
                "media_id": "synthetic-video", "author": "Synthetic author"}}
            context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
            result = await submit_journal_guarded_batch(self.writer, self.latch, device.token, device.device_id,
                json.dumps([event]).encode(), context, root=root, clock=lambda: datetime.fromtimestamp(1016, UTC))
            self.assertEqual(result, ["accepted"])
            with patch("personalcontext.jobs.repository.time.time", return_value=1016):
                job = await self.writer.submit(partial(repository.claim, kinds=("event.normalize.v1",), lease_seconds=60))
            self.assertIsNotNone(job)

            def operation(connection):
                connection.execute("INSERT INTO app_metadata(key,value) VALUES ('synthetic-media','ok')")
                return True

            async def commit():
                return await submit_guarded_event_commit(self.writer, self.latch, event["event_id"], job[3], context,
                    operation, root=root, clock=lambda: datetime.fromtimestamp(1017, UTC))

            self.assertTrue(await commit())
            await self.writer.submit(lambda c: c.execute("DELETE FROM app_metadata WHERE key='synthetic-media'"))
            await self.writer.submit(lambda c: c.execute("UPDATE events SET payload_json=json_set(payload_json, '$.author', ?)",
                                                         ("password=synthetic",)))
            self.assertIsNone(await commit())
            await self.writer.submit(lambda c: c.execute("UPDATE events SET payload_json=json_set(payload_json, '$.author', ?)",
                                                         ("Synthetic author",)))
            append_identity(root, event["event_id"], self.source, event["source_event_key"])
            self.assertIsNone(await commit())
            self.assertEqual(await self.writer.submit(lambda c: c.execute(
                "SELECT count(*) FROM app_metadata WHERE key='synthetic-media'").fetchone()[0]), 0)
