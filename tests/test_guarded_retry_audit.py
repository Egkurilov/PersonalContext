"""Synthetic retry and payload-free audit must commit or roll back together."""

import sqlite3
import sys
import unittest
from datetime import UTC, datetime
from unittest.mock import patch

import test_guarded_job_retry as fixture


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetryAuditTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.GuardedJobRetryTests.asyncSetUp
    asyncTearDown = fixture.GuardedJobRetryTests.asyncTearDown
    prepare = fixture.GuardedJobRetryTests.prepare
    submit = fixture.GuardedJobRetryTests.submit
    setup_event = fixture.GuardedJobRetryTests.setup_event
    fail_job = fixture.GuardedJobRetryTests.fail_job
    retry = fixture.GuardedJobRetryTests.retry
    job = fixture.GuardedJobRetryTests.job

    async def records(self):
        return await self.writer.submit(lambda c: c.execute(
            "SELECT event_type,actor,status,occurred_at,correlation_id FROM security_audit "
            "WHERE event_type='job_retry'").fetchall())

    async def test_success_is_audited_once_without_identifiers_or_payload(self):
        await self.setup_event()
        await self.fail_job()
        self.assertTrue(await self.retry())
        self.assertIsNone(await self.retry())
        rows = await self.records()
        self.assertEqual([row[:4] for row in rows], [("job_retry", "owner", "success", 1017),
                                                      ("job_retry", "anonymous", "denied", 1017)])
        self.assertNotIn(self.event["event_id"], repr(rows))
        self.assertNotIn(self.source, repr(rows))
        self.assertNotIn("example.org", repr(rows))

    async def test_audit_failure_rolls_back_the_retry(self):
        await self.setup_event()
        await self.fail_job()
        with (patch("personalcontext.jobs.event_guard.retry.record_audit", create=True,
                    side_effect=sqlite3.IntegrityError("synthetic")), self.assertRaises(sqlite3.IntegrityError)):
            await self.retry()
        self.assertEqual(await self.job(), ("failed", 5, None, None))
        self.assertEqual(await self.records(), [])
        self.assertTrue(self.latch.is_paused())

    async def test_final_privacy_failure_rolls_back_the_audit(self):
        await self.setup_event()
        await self.fail_job()
        await self.writer.submit(lambda c: c.execute("UPDATE events SET expires_at=1018"))
        moments = iter((1017, 1018))
        self.assertIsNone(await self.retry(clock=lambda: datetime.fromtimestamp(next(moments), UTC)))
        self.assertEqual(await self.job(), ("failed", 5, None, None))
        self.assertEqual([row[:4] for row in await self.records()], [("job_retry", "anonymous", "denied", 1018)])
