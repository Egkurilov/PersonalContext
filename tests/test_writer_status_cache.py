"""Previously prepared statements cannot bypass status-write restrictions."""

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


class WriterStatusCacheTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "synthetic.db"
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("CREATE TABLE events(id INTEGER PRIMARY KEY, value INTEGER)")
            connection.execute("CREATE TABLE owner_sessions(id INTEGER PRIMARY KEY, value INTEGER)")
            connection.execute("INSERT INTO events VALUES(1,0)")
            connection.execute("INSERT INTO owner_sessions VALUES(1,0)")
            connection.commit()
        self.writer = Writer(self.path)
        await self.writer.start()

    async def asyncTearDown(self):
        await self.writer.close()
        self.directory.cleanup()

    async def assert_cached_write_blocked(self, statement):
        await self.writer.submit(lambda connection: connection.execute(statement))
        token = await self.writer.submit(capture_token)

        def illicit(connection, _token, _now):
            connection.execute(statement)
            return True, True

        with (patch("personalcontext.jobs.status_writer.authorize_and_empty", side_effect=illicit),
              self.assertRaises(sqlite3.DatabaseError)):
            await self.writer.submit(partial(status_authorization, token="synthetic"))
        self.assertTrue(await self.writer.submit(partial(token_unchanged, token=token)))
        with closing(sqlite3.connect(self.path)) as reader:
            self.assertEqual(reader.execute("SELECT value FROM events WHERE id=1").fetchone(), (1,))

    async def test_cached_direct_ledger_write_is_denied(self):
        await self.assert_cached_write_blocked("UPDATE events SET value=value+1 WHERE id=1")

    async def test_cached_triggered_ledger_write_is_denied(self):
        await self.writer.submit(lambda connection: connection.execute(
            "CREATE TRIGGER synthetic_trigger AFTER UPDATE ON owner_sessions "
            "BEGIN UPDATE events SET value=value+1 WHERE id=1; END"))
        await self.assert_cached_write_blocked("UPDATE owner_sessions SET value=value+1 WHERE id=1")
