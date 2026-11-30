"""Retry denials are payload-free and bounded across concurrent attempts."""

import asyncio
import sqlite3
import sys
import unittest
from datetime import UTC, datetime
from unittest.mock import patch

import test_guarded_job_retry as fixture

from personalcontext.jobs.writer import Writer


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetryDenialAuditTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.GuardedJobRetryTests.asyncSetUp
    asyncTearDown = fixture.GuardedJobRetryTests.asyncTearDown
    prepare = fixture.GuardedJobRetryTests.prepare
    submit = fixture.GuardedJobRetryTests.submit
    setup_event = fixture.GuardedJobRetryTests.setup_event
    fail_job = fixture.GuardedJobRetryTests.fail_job
    retry = fixture.GuardedJobRetryTests.retry
    job = fixture.GuardedJobRetryTests.job

    async def denials(self):
        return await self.writer.submit(lambda c: c.execute(
            "SELECT event_type,actor,status,occurred_at,correlation_id FROM security_audit "
            "WHERE event_type='job_retry' AND status='denied' ORDER BY id").fetchall())

    async def test_concurrent_denials_are_bounded_and_do_not_identify_the_event(self):
        await self.setup_event()
        await self.fail_job()
        results = await asyncio.gather(*(self.retry(token="synthetic-invalid") for _ in range(8)))
        self.assertEqual(results, [None] * 8)
        rows = await self.denials()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][:4], ("job_retry", "anonymous", "denied", 1017))
        for value in (self.event["event_id"], self.source, "example.org", "synthetic-invalid"):
            self.assertNotIn(value, repr(rows))
        self.assertEqual(await self.job(), ("failed", 5, None, None))

    async def test_bound_persists_and_clock_rollback_does_not_create_records(self):
        await self.setup_event()
        await self.fail_job()
        await self.retry(token="synthetic-invalid", clock=lambda: datetime.fromtimestamp(1017, UTC))
        await self.writer.close()
        self.writer = Writer(self.path, on_storage_failure=self.latch.pause)
        await self.writer.start()
        for now in (1018, 1000, 1076, 1077):
            await self.retry(token="synthetic-invalid", clock=lambda now=now: datetime.fromtimestamp(now, UTC))
        self.assertEqual([row[3] for row in await self.denials()], [1017, 1077])

    async def test_invalid_watermark_and_audit_failure_never_requeue(self):
        await self.setup_event()
        await self.fail_job()
        await self.writer.submit(lambda c: c.execute(
            "INSERT INTO app_metadata(key,value) VALUES ('audit.job_retry.denied_at','invalid')"))
        with self.assertRaises(ValueError):
            await self.retry(token="synthetic-invalid")
        self.assertEqual(await self.denials(), [])
        await self.writer.submit(lambda c: c.execute("DELETE FROM app_metadata WHERE key='audit.job_retry.denied_at'"))
        with (patch("personalcontext.audit.retry_denial.record_audit", side_effect=sqlite3.IntegrityError("synthetic")),
              self.assertRaises(sqlite3.IntegrityError)):
            await self.retry(token="synthetic-invalid")
        self.assertEqual(await self.job(), ("failed", 5, None, None))
        self.assertEqual(await self.denials(), [])

    async def test_watermark_write_failure_rolls_back_denial_record(self):
        await self.setup_event()
        await self.fail_job()
        await self.writer.submit(lambda c: c.execute(
            "CREATE TRIGGER synthetic_watermark_error BEFORE INSERT ON app_metadata "
            "WHEN NEW.key='audit.job_retry.denied_at' BEGIN SELECT RAISE(ABORT,'synthetic'); END"))
        with self.assertRaises(sqlite3.IntegrityError):
            await self.retry(token="synthetic-invalid")
        self.assertEqual(await self.denials(), [])
        self.assertEqual(await self.job(), ("failed", 5, None, None))
