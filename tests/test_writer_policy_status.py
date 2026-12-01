"""Policy status reads cannot mutate retention inputs or invalidate snapshots."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from functools import partial
from pathlib import Path
from unittest.mock import patch

from personalcontext.jobs.ledger_token import capture_token, token_unchanged
from personalcontext.jobs.writer import Writer
from personalcontext.privacy.policy_status import policy_snapshot


class PolicyStatusWriterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "synthetic.db"
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("CREATE TABLE events(id INTEGER PRIMARY KEY, value INTEGER)")
            connection.execute("CREATE TABLE owner_sessions(id INTEGER PRIMARY KEY, value INTEGER)")
            connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY, value INTEGER)")
            connection.execute("INSERT INTO events VALUES(1,0)")
            connection.execute("INSERT INTO owner_sessions VALUES(1,0)")
            connection.execute("INSERT INTO app_metadata VALUES('synthetic',0)")
            connection.commit()
        self.writer = Writer(self.path)
        await self.writer.start()

    async def asyncTearDown(self):
        await self.writer.close()
        self.directory.cleanup()

    @staticmethod
    def touch(connection, _token, _now):
        connection.execute("UPDATE owner_sessions SET value=value+1 WHERE id=1")
        return True

    async def test_session_touch_does_not_invalidate_retention_snapshot(self):
        token = await self.writer.submit(capture_token)
        with (patch("personalcontext.privacy.policy_status.session_active", side_effect=self.touch),
              patch("personalcontext.privacy.policy_status.load_policy", return_value=None)):
            self.assertEqual(await self.writer.submit(partial(policy_snapshot, token="synthetic")), (True, None))
        self.assertTrue(await self.writer.submit(partial(token_unchanged, token=token)))

    async def test_triggered_ledger_and_metadata_writes_are_denied(self):
        for table, assignment in (("events", "value=value+1"), ("app_metadata", "value=value+1")):
            with self.subTest(table=table):
                statement = f"CREATE TRIGGER synthetic AFTER UPDATE ON owner_sessions BEGIN UPDATE {table} SET {assignment}; END"
                await self.writer.submit(lambda c, sql=statement: c.execute(sql))
                token = await self.writer.submit(capture_token)
                with (patch("personalcontext.privacy.policy_status.session_active", side_effect=self.touch),
                      self.assertRaises(sqlite3.DatabaseError)):
                    await self.writer.submit(partial(policy_snapshot, token="synthetic"))
                self.assertTrue(await self.writer.submit(partial(token_unchanged, token=token)))
                await self.writer.submit(lambda c: c.execute("DROP TRIGGER synthetic"))
