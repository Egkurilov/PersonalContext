"""Owner status must not invalidate an unrelated retention snapshot."""

import sqlite3
import unittest
from functools import partial
from unittest.mock import patch

import test_writer_ledger_token as fixture

from personalcontext.ingest.deletion.retention_status import retention_snapshot
from personalcontext.jobs.ledger_token import capture_token, token_unchanged


class RetentionStatusTokenTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WriterLedgerTokenTests.asyncSetUp
    asyncTearDown = fixture.WriterLedgerTokenTests.asyncTearDown

    async def test_session_touch_does_not_invalidate_snapshot(self):
        await self.writer.submit(lambda db: db.execute("CREATE TABLE app_metadata(key TEXT,value TEXT)"))
        token = await self.writer.submit(capture_token)

        def authorize(db, _token, _now):
            db.execute("UPDATE owner_sessions SET value=value+1")
            return True

        with patch("personalcontext.ingest.deletion.retention_status.session_active", side_effect=authorize):
            self.assertEqual(await self.writer.submit(partial(retention_snapshot, token="synthetic")), "unconfigured")
        self.assertTrue(await self.writer.submit(partial(token_unchanged, token=token)))

    async def test_session_trigger_cannot_change_retention_metadata(self):
        await self.writer.submit(lambda db: db.execute("CREATE TABLE app_metadata(key TEXT,value TEXT)"))
        await self.writer.submit(lambda db: db.execute("INSERT INTO app_metadata VALUES ('synthetic','unchanged')"))
        await self.writer.submit(lambda db: db.execute("CREATE TRIGGER synthetic_trigger AFTER UPDATE ON owner_sessions "
                                                       "BEGIN UPDATE app_metadata SET value='modified'; END"))
        token = await self.writer.submit(capture_token)

        def authorize(db, _token, _now):
            db.execute("UPDATE owner_sessions SET value=value+1")
            return True

        with (patch("personalcontext.ingest.deletion.retention_status.session_active", side_effect=authorize),
              self.assertRaises(sqlite3.DatabaseError)):
            await self.writer.submit(partial(retention_snapshot, token="synthetic"))
        self.assertTrue(await self.writer.submit(partial(token_unchanged, token=token)))
        value = await self.writer.submit(lambda db: db.execute("SELECT value FROM app_metadata").fetchone()[0])
        self.assertEqual(value, "unchanged")
