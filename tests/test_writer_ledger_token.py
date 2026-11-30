"""The writer's synthetic ledger token distinguishes relevant and external writes."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from functools import partial
from pathlib import Path
from unittest.mock import patch

from personalcontext.jobs.ledger_token import capture_token, token_unchanged
from personalcontext.jobs.status_writer import status_authorization
from personalcontext.jobs.writer import Writer


class WriterLedgerTokenTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "synthetic.db"
        with closing(sqlite3.connect(self.path)) as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("CREATE TABLE events(id INTEGER PRIMARY KEY,value INTEGER)")
            c.execute("CREATE TABLE jobs(id INTEGER PRIMARY KEY,value INTEGER)")
            c.execute("CREATE TABLE owner_sessions(id INTEGER PRIMARY KEY,value INTEGER)")
            c.execute("INSERT INTO events VALUES (1,0)")
            c.execute("INSERT INTO jobs VALUES (1,0)")
            c.execute("INSERT INTO owner_sessions VALUES (1,0)")
            c.commit()
        self.writer = Writer(self.path)
        await self.writer.start()

    async def asyncTearDown(self):
        await self.writer.close()
        self.directory.cleanup()

    async def unchanged(self, token):
        return await self.writer.submit(partial(token_unchanged, token=token))

    async def test_unrecognized_local_write_invalidates_conservatively(self):
        token = await self.writer.submit(capture_token)
        await self.writer.submit(lambda c: c.execute("UPDATE owner_sessions SET value=value+1"))
        self.assertFalse(await self.unchanged(token))

    async def test_repeated_cached_sql_and_rollback_invalidate(self):
        for table in ("events", "jobs"):
            for _ in range(3):
                token = await self.writer.submit(capture_token)
                await self.writer.submit(lambda c, name=table: c.execute(f"UPDATE {name} SET value=value+1"))
                self.assertFalse(await self.unchanged(token))
        token = await self.writer.submit(capture_token)
        def rolled_back(c):
            c.execute("UPDATE events SET value=value+1")
            c.rollback()
        await self.writer.submit(rolled_back)
        self.assertFalse(await self.unchanged(token))

    async def test_schema_change_and_external_write_invalidate(self):
        token = await self.writer.submit(capture_token)
        await self.writer.submit(lambda c: c.execute("CREATE TABLE synthetic_other(id INTEGER)"))
        self.assertFalse(await self.unchanged(token))
        token = await self.writer.submit(capture_token)
        with closing(sqlite3.connect(self.path)) as other:
            other.execute("UPDATE owner_sessions SET value=value+1")
            other.commit()
        self.assertFalse(await self.unchanged(token))

    async def test_authorizer_cannot_be_removed_through_connection_api(self):
        with self.assertRaises(RuntimeError):
            await self.writer.submit(lambda c: c.set_authorizer(None))
        token = await self.writer.submit(capture_token)
        await self.writer.submit(lambda c: c.execute("DELETE FROM jobs WHERE id=1"))
        self.assertFalse(await self.unchanged(token))

    async def test_triggered_ledger_write_invalidates(self):
        await self.writer.submit(lambda c: c.execute(
            "CREATE TRIGGER synthetic_trigger AFTER UPDATE ON owner_sessions "
            "BEGIN UPDATE events SET value=value+1 WHERE id=1; END"))
        token = await self.writer.submit(capture_token)
        await self.writer.submit(lambda c: c.execute("UPDATE owner_sessions SET value=value+1"))
        self.assertFalse(await self.unchanged(token))

    async def test_token_capture_requires_its_own_writer_operation(self):
        with self.assertRaises(RuntimeError):
            await self.writer.submit(lambda c: capture_token(c))

    async def test_allowlisted_status_cannot_change_ledger_or_schema(self):
        token = await self.writer.submit(capture_token)
        for sql in ("UPDATE events SET value=value+1", "CREATE TABLE synthetic_illegal(id INTEGER)",
                    "PRAGMA writable_schema=ON"):
            def illicit(c, _token, _now, statement=sql):
                c.execute(statement)
                return True, True
            with (patch("personalcontext.jobs.status_writer.authorize_and_empty", side_effect=illicit),
                  self.assertRaises(sqlite3.DatabaseError)):
                await self.writer.submit(partial(status_authorization, token="synthetic"))
        self.assertTrue(await self.unchanged(token))

    async def test_allowlisted_status_cannot_write_ledger_through_trigger(self):
        await self.writer.submit(lambda c: c.execute(
            "CREATE TRIGGER synthetic_trigger AFTER UPDATE ON owner_sessions "
            "BEGIN UPDATE events SET value=value+1 WHERE id=1; END"))
        token = await self.writer.submit(capture_token)
        def illicit(c, _token, _now):
            c.execute("UPDATE owner_sessions SET value=value+1")
            return True, True
        with (patch("personalcontext.jobs.status_writer.authorize_and_empty", side_effect=illicit),
              self.assertRaises(sqlite3.DatabaseError)):
            await self.writer.submit(partial(status_authorization, token="synthetic"))
        self.assertTrue(await self.unchanged(token))
