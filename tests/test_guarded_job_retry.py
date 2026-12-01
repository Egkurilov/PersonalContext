"""Failed synthetic event jobs require fresh owner and privacy authorization."""

import asyncio
import sys
import unittest
from datetime import UTC, datetime
from functools import partial
from unittest.mock import patch

import test_guarded_event_commit as fixture

from personalcontext.ingest.deletion.store import append_identity
from personalcontext.jobs import repository
from personalcontext.jobs.event_guard.retry import retry_failed_event
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class GuardedJobRetryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.GuardedEventCommitTests.asyncSetUp
    asyncTearDown = fixture.GuardedEventCommitTests.asyncTearDown
    prepare = fixture.GuardedEventCommitTests.prepare
    submit = fixture.GuardedEventCommitTests.submit
    setup_event = fixture.GuardedEventCommitTests.setup_event
    commit = fixture.GuardedEventCommitTests.commit
    result_count = fixture.GuardedEventCommitTests.result_count

    async def fail_job(self):
        await self.writer.submit(lambda c: c.execute(
            "UPDATE jobs SET status='failed',attempts=5,lease_token=NULL,lease_until=NULL"))

    async def retry(self, *, token=None, csrf=None, context=None, clock=None):
        return await retry_failed_event(self.writer, self.latch, self.event["event_id"],
            self.owner.token if token is None else token, self.owner.csrf if csrf is None else csrf,
            self.context if context is None else context, root=self.root,
            clock=clock or (lambda: datetime.fromtimestamp(1017, UTC)))

    async def job(self):
        return await self.writer.submit(lambda c: c.execute(
            "SELECT status,attempts,lease_token,lease_until FROM jobs").fetchone())

    async def test_only_one_owner_authorized_retry_resets_a_failed_job(self):
        await self.setup_event()
        self.assertIsNone(await self.retry())
        await self.fail_job()
        self.assertIsNone(await self.retry(token="synthetic-invalid"))
        self.assertIsNone(await self.retry(csrf="synthetic-invalid"))
        self.assertEqual(await self.job(), ("failed", 5, None, None))
        results = await asyncio.gather(self.retry(), self.retry())
        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(None), 1)
        self.assertEqual(await self.job(), ("pending", 0, None, None))

    async def test_revoked_device_expired_event_and_untrusted_context_are_denied(self):
        await self.setup_event()
        await self.fail_job()
        bad_context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=None, sensitivity="ordinary")
        self.assertIsNone(await self.retry(context=bad_context))
        for change, restore in (("UPDATE devices SET revoked_at=1017", "UPDATE devices SET revoked_at=NULL"),
                                ("UPDATE events SET expires_at=1017", "UPDATE events SET expires_at=99999999"),
                                ("UPDATE sources SET paused=1", "UPDATE sources SET paused=0"),
                                ("DELETE FROM privacy_filter_rules", ("INSERT INTO privacy_filter_rules(kind,value) "
                                 "VALUES ('allowed_domains','example.org')")),
                                ("UPDATE jobs SET kind='synthetic'", "UPDATE jobs SET kind='event.normalize.v1'"),
                                ("UPDATE jobs SET attempts=4", "UPDATE jobs SET attempts=5")):
            await self.writer.submit(lambda c, sql=change: c.execute(sql))
            self.assertIsNone(await self.retry())
            self.assertEqual((await self.job())[0], "failed")
            await self.writer.submit(lambda c, sql=restore: c.execute(sql))
            self.assertEqual(await self.job(), ("failed", 5, None, None))

    async def test_marker_and_pause_deny_retry_without_changing_job(self):
        await self.setup_event()
        await self.fail_job()
        self.latch.pause()
        self.assertIsNone(await self.retry())
        self.assertTrue(self.latch.drain())
        self.assertTrue(self.latch.resume_if_unchanged(self.latch.generation()))
        append_identity(self.root, self.event["event_id"], self.source, self.event["source_event_key"])
        self.assertIsNone(await self.retry())
        self.assertEqual(await self.job(), ("failed", 5, None, None))

    async def test_final_expiry_rolls_back_requeue(self):
        await self.setup_event()
        await self.fail_job()
        await self.writer.submit(lambda c: c.execute("UPDATE events SET expires_at=1018"))
        moments = iter((1017, 1018))
        self.assertIsNone(await self.retry(clock=lambda: datetime.fromtimestamp(next(moments), UTC)))
        self.assertEqual(await self.job(), ("failed", 5, None, None))

    async def test_retry_requires_a_fresh_lease_to_commit(self):
        await self.setup_event()
        await self.fail_job()
        self.assertTrue(await self.retry())
        self.assertIsNone(await self.commit())
        with patch("personalcontext.jobs.repository.time.time", return_value=1017):
            claimed = await self.writer.submit(partial(repository.claim, kinds=("event.normalize.v1",), lease_seconds=60))
        self.assertIsNotNone(claimed)
        self.assertNotEqual(claimed[3], self.token)
        self.assertIsNone(await self.commit())
        self.assertTrue(await self.commit(token=claimed[3]))
        self.assertEqual(await self.result_count(), 1)

    async def test_missing_journal_fails_closed_without_requeue(self):
        await self.setup_event()
        await self.fail_job()
        (self.root / "journal.bin").unlink()
        with self.assertRaises(RuntimeError):
            await self.retry()
        self.assertTrue(self.latch.is_paused())
        self.assertEqual(await self.job(), ("failed", 5, None, None))
