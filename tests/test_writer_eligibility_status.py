"""Eligibility checks may touch sessions, not deletion or ledger metadata."""

import sqlite3
import unittest
from functools import partial
from unittest.mock import patch

import test_writer_policy_status as fixture

from personalcontext.ingest.deletion.provision.eligibility import eligibility_snapshot
from personalcontext.jobs.ledger_token import capture_token, token_unchanged


class EligibilityWriterTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.PolicyStatusWriterTests.asyncSetUp
    asyncTearDown = fixture.PolicyStatusWriterTests.asyncTearDown
    touch = staticmethod(fixture.PolicyStatusWriterTests.touch)

    async def test_session_touch_does_not_invalidate_snapshot(self):
        token = await self.writer.submit(capture_token)
        with (patch("personalcontext.ingest.deletion.provision.eligibility.session_active", side_effect=self.touch),
              patch("personalcontext.ingest.deletion.provision.eligibility.empty_profile", return_value=True)):
            state = await self.writer.submit(partial(eligibility_snapshot, token="synthetic", fresh=True))
        self.assertEqual(state, (True, "ready"))
        self.assertTrue(await self.writer.submit(partial(token_unchanged, token=token)))

    async def test_session_trigger_cannot_change_retention_metadata(self):
        await self.writer.submit(lambda c: c.execute(
            "CREATE TRIGGER synthetic AFTER UPDATE ON owner_sessions BEGIN UPDATE app_metadata SET value=1; END"))
        token = await self.writer.submit(capture_token)
        with (patch("personalcontext.ingest.deletion.provision.eligibility.session_active", side_effect=self.touch),
              self.assertRaises(sqlite3.DatabaseError)):
            await self.writer.submit(partial(eligibility_snapshot, token="synthetic", fresh=True))
        self.assertTrue(await self.writer.submit(partial(token_unchanged, token=token)))
