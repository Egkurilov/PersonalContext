"""A state event job rechecks consent, lease and deletion marker before commit."""

import json
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_device_capture_guard as fixture
from test_tls_file_acl import protect_fixture
from test_windows_active import windows_event

from personalcontext.ingest.deletion.binding import bind_journal, reconcile_bound
from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch
from personalcontext.ingest.deletion.store import append_identity, initialize_store
from personalcontext.jobs import repository
from personalcontext.jobs.event_guard.commit import submit_guarded_event_commit
from personalcontext.jobs.event_guard.retry import retry_failed_event
from personalcontext.privacy.policy_store import PolicyDraft, save_policy
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.sources.registry import create_source, set_source_pause


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class WindowsStateGuardTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.DeviceCaptureGuardTests.asyncSetUp
    asyncTearDown = fixture.DeviceCaptureGuardTests.asyncTearDown

    async def test_interval_job_commit_and_tombstone_recheck(self):
        await self.exercise_job_commit_and_tombstone(False)

    async def test_point_job_commit_and_tombstone_recheck(self):
        await self.exercise_job_commit_and_tombstone(True)

    async def exercise_job_commit_and_tombstone(self, point):
        device = self.devices[0]
        source = await self.writer.submit(partial(create_source, token=self.owner.token, csrf=self.owner.csrf,
            device_id=device.device_id, kind="windows", now=1010))
        event = windows_event(device.device_id, source.source_id) | {"kind": "lock", "payload": {}, "policy_version": 2}
        if point:
            event.update(granularity="point", ended_at=None, duration_ms=None)
        context = SanitizerContext(private=False, sensitivity="ordinary")
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                             csrf=self.owner.csrf, now=1011)))
            grant = PolicyDraft(False, 600, frozenset({source.source_id}), frozenset(),
                                frozenset({(source.source_id, "metadata")}))
            await self.writer.submit(partial(save_policy, token=self.owner.token, csrf=self.owner.csrf,
                                             expected_version=1, draft=grant, now=1012))
            await self.writer.submit(partial(set_source_pause, token=self.owner.token, csrf=self.owner.csrf,
                                             source_id=source.source_id, expected_revision=1, paused=False, now=1014))
            result = await submit_journal_guarded_batch(self.writer, self.latch, device.token, device.device_id,
                json.dumps([event]).encode(), context, root=root, clock=lambda: datetime.fromtimestamp(1016, UTC))
            self.assertEqual(result, ["accepted"])
            with patch("personalcontext.jobs.repository.time", SimpleNamespace(time=lambda: 1016.0)):
                claim = await self.writer.submit(partial(repository.claim, kinds=("event.normalize.v1",), lease_seconds=60))
            self.assertIsNotNone(claim)

            def operation(connection):
                connection.execute("INSERT INTO app_metadata(key,value) VALUES ('synthetic-state','ok')")
                return True

            async def commit():
                return await submit_guarded_event_commit(self.writer, self.latch, event["event_id"], claim[3],
                    context, operation, root=root, clock=lambda: datetime.fromtimestamp(1017, UTC))

            self.assertTrue(await commit())
            await self.writer.submit(lambda c: c.execute(
                "UPDATE jobs SET status='failed',attempts=5,lease_token=NULL,lease_until=NULL"))
            self.assertIsNone(await retry_failed_event(self.writer, self.latch, event["event_id"],
                self.owner.token, self.owner.csrf, context, root=root, clock=lambda: datetime.fromtimestamp(1017, UTC)))
            await self.writer.submit(lambda c: c.execute(
                "UPDATE jobs SET status='running',attempts=?,lease_token=?,lease_until=?",
                (claim[2], claim[3], 1076)))
            append_identity(root, event["event_id"], source.source_id, event["source_event_key"])
            self.assertIsNone(await commit())
            self.assertEqual(await self.writer.submit(lambda c: c.execute(
                "SELECT count(*) FROM app_metadata WHERE key='synthetic-state'").fetchone()[0]), 1)
            with patch("personalcontext.jobs.repository.time", SimpleNamespace(time=lambda: 1017.0)):
                await self.writer.submit(partial(repository.finish, key=claim[0], token=claim[3], attempts=claim[2], succeeded=False))
            self.assertEqual(await self.writer.submit(partial(reconcile_bound, root=root)), 1)
            self.assertEqual(await self.writer.submit(lambda c: c.execute("SELECT count(*) FROM events").fetchone()[0]), 0)
            replay = await submit_journal_guarded_batch(self.writer, self.latch, device.token, device.device_id,
                json.dumps([event]).encode(), context, root=root, clock=lambda: datetime.fromtimestamp(1017, UTC))
            self.assertEqual(replay, ["rejected"])
