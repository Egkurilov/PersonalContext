"""Synthetic event writes must recheck the journal, lease and current privacy state."""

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
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.store import append_identity, initialize_store
from personalcontext.jobs import repository
from personalcontext.jobs.event_guard.commit import submit_guarded_event_commit
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class GuardedEventCommitTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    async def setup_event(self):
        journal_directory = tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"])
        self.addCleanup(journal_directory.cleanup)
        parent = Path(journal_directory.name)
        self.root = parent / "journal"
        self.root.mkdir()
        protect_fixture(parent, self.root)
        initialize_store(self.root)
        self.assertTrue(await self.writer.submit(partial(bind_journal, root=self.root, token=self.owner.token,
                                                         csrf=self.owner.csrf, now=1011)))
        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        with patch("personalcontext.jobs.repository.time.time", return_value=1016):
            job = await self.writer.submit(partial(repository.claim, kinds=("event.normalize.v1",), lease_seconds=60))
        self.token = job[3]
        self.context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False,
                                        sensitivity="ordinary")
    async def commit(self, operation=None, token=None, timestamp=1017):
        def write(connection):
            connection.execute("INSERT INTO app_metadata(key,value) VALUES ('synthetic-result','ok')")
            return True
        return await submit_guarded_event_commit(self.writer, self.latch, self.event["event_id"],
            token or self.token, self.context, operation or write, root=self.root,
            clock=lambda: datetime.fromtimestamp(timestamp, UTC))
    async def result_count(self):
        return await self.writer.submit(lambda c: c.execute(
            "SELECT count(*) FROM app_metadata WHERE key='synthetic-result'").fetchone()[0])
    async def test_live_lease_commits_and_wrong_lease_does_not(self):
        await self.setup_event()
        self.assertIsNone(await self.commit(token="wrong"))
        self.assertEqual(await self.result_count(), 0)
        self.assertTrue(await self.commit())
        self.assertEqual(await self.result_count(), 1)
    async def test_expired_lease_does_not_commit(self):
        await self.setup_event()
        self.assertIsNone(await self.commit(timestamp=1076))
        self.assertEqual(await self.result_count(), 0)
    async def test_deletion_marker_blocks_late_write(self):
        await self.setup_event()
        append_identity(self.root, self.event["event_id"], self.source, self.event["source_event_key"])
        self.assertIsNone(await self.commit())
        self.assertEqual(await self.result_count(), 0)
    async def test_pause_during_callback_rolls_back(self):
        await self.setup_event()
        def pause_and_write(connection):
            connection.execute("INSERT INTO app_metadata(key,value) VALUES ('synthetic-result','ok')")
            self.latch.pause()
            return True
        self.assertIsNone(await self.commit(operation=pause_and_write))
        self.assertEqual(await self.result_count(), 0)
    async def test_lease_changed_inside_callback_rolls_back(self):
        await self.setup_event()
        def change_lease(connection):
            connection.execute("INSERT INTO app_metadata(key,value) VALUES ('synthetic-result','ok')")
            connection.execute("UPDATE jobs SET lease_token='different'")
            return True
        self.assertIsNone(await self.commit(operation=change_lease))
        self.assertEqual(await self.result_count(), 0)
    async def test_policy_changed_inside_callback_rolls_back(self):
        await self.setup_event()
        def change_policy(connection):
            connection.execute("INSERT INTO app_metadata(key,value) VALUES ('synthetic-result','ok')")
            connection.execute("UPDATE capture_policy SET paused=1")
            return True
        self.assertIsNone(await self.commit(operation=change_policy))
        self.assertEqual(await self.result_count(), 0)
    async def test_revoked_device_paused_source_and_denied_filter_reject(self):
        await self.setup_event()
        changes = (
            ("UPDATE devices SET revoked_at=1017", "UPDATE devices SET revoked_at=NULL"),
            ("UPDATE sources SET paused=1", "UPDATE sources SET paused=0"),
            ("DELETE FROM privacy_filter_rules", ("INSERT INTO privacy_filter_rules(kind,value) "
             "VALUES ('allowed_domains','example.org')")),
        )
        for change, restore in changes:
            with self.subTest(change=change):
                await self.writer.submit(lambda c, sql=change: c.execute(sql))
                self.assertIsNone(await self.commit())
                self.assertEqual(await self.result_count(), 0)
                await self.writer.submit(lambda c, sql=restore: c.execute(sql))
    async def test_expired_event_and_policy_version_change_reject(self):
        await self.setup_event()
        await self.writer.submit(lambda c: c.execute("UPDATE events SET expires_at=1017"))
        self.assertIsNone(await self.commit())
        await self.writer.submit(lambda c: c.execute("UPDATE events SET expires_at=99999999,policy_version=2"))
        self.assertIsNone(await self.commit())
        self.assertEqual(await self.result_count(), 0)
