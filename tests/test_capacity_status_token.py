"""Capacity authorization cannot invalidate or mutate an active ledger scan."""

import sqlite3
import unittest
from functools import partial
from unittest.mock import patch

import test_writer_ledger_token as fixture

from personalcontext.ingest.deletion.capacity_status.authorize import authorize_capacity
from personalcontext.jobs.ledger_token import capture_token, token_unchanged


class CapacityStatusTokenTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WriterLedgerTokenTests.asyncSetUp
    asyncTearDown = fixture.WriterLedgerTokenTests.asyncTearDown

    async def test_authorization_update_does_not_invalidate_scan(self):
        token = await self.writer.submit(capture_token)
        def authorize(db, _token, _now):
            db.execute("UPDATE owner_sessions SET value=value+1")
            return True
        with patch("personalcontext.ingest.deletion.capacity_status.authorize.session_active", side_effect=authorize):
            self.assertTrue(await self.writer.submit(partial(authorize_capacity, token="synthetic")))
        self.assertTrue(await self.writer.submit(partial(token_unchanged, token=token)))

    async def test_trigger_cannot_write_ledger_from_authorization(self):
        await self.writer.submit(lambda db: db.execute(
            "CREATE TRIGGER synthetic_trigger AFTER UPDATE ON owner_sessions "
            "BEGIN UPDATE events SET value=value+1 WHERE id=1; END"))
        token = await self.writer.submit(capture_token)
        def authorize(db, _token, _now):
            db.execute("UPDATE owner_sessions SET value=value+1")
            return True
        with (patch("personalcontext.ingest.deletion.capacity_status.authorize.session_active", side_effect=authorize),
              self.assertRaises(sqlite3.DatabaseError)):
            await self.writer.submit(partial(authorize_capacity, token="synthetic"))
        self.assertTrue(await self.writer.submit(partial(token_unchanged, token=token)))

    async def test_authorization_cannot_write_ledger_or_schema_directly(self):
        token = await self.writer.submit(capture_token)
        for sql in ("UPDATE events SET value=value+1", "CREATE TABLE synthetic_illegal(id INTEGER)",
                    "PRAGMA writable_schema=ON"):
            def authorize(db, _token, _now, statement=sql):
                db.execute(statement)
                return True
            with (patch("personalcontext.ingest.deletion.capacity_status.authorize.session_active", side_effect=authorize),
                  self.assertRaises(sqlite3.DatabaseError)):
                await self.writer.submit(partial(authorize_capacity, token="synthetic"))
        self.assertTrue(await self.writer.submit(partial(token_unchanged, token=token)))
