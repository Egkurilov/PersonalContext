"""Preview writer permissions protect retention snapshots and ledger tables."""

import sqlite3
import unittest
from functools import partial
from unittest.mock import patch

import test_writer_policy_status as fixture

from personalcontext.ingest.deletion.preview.snapshot import snapshot
from personalcontext.jobs.ledger_token import capture_token, token_unchanged
from personalcontext.privacy.runtime.latch import CaptureLatch


class PreviewWriterTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.PolicyStatusWriterTests.asyncSetUp
    asyncTearDown = fixture.PolicyStatusWriterTests.asyncTearDown

    async def prepare(self):
        def schema(db):
            db.execute("CREATE TABLE alembic_version(version_num TEXT)")
            db.execute("INSERT INTO alembic_version VALUES ('0021')")
            db.execute("ALTER TABLE events ADD COLUMN event_id TEXT")
            db.execute("ALTER TABLE events ADD COLUMN job_key TEXT")
            db.execute("ALTER TABLE events ADD COLUMN expires_at INTEGER")
            db.execute("ALTER TABLE events ADD COLUMN source_id TEXT")
            db.execute("ALTER TABLE events ADD COLUMN source_event_key TEXT")
            db.execute("CREATE TABLE contents(event_id TEXT,expires_at INTEGER)")
            db.execute("CREATE TABLE jobs(idempotency_key TEXT)")
        await self.writer.submit(schema)

    @staticmethod
    def authorize(db, _token, _csrf, _now):
        db.execute("UPDATE owner_sessions SET value=value+1 WHERE id=1")
        return True

    async def test_session_touch_does_not_invalidate_snapshot(self):
        await self.prepare()
        latch = CaptureLatch()
        token = await self.writer.submit(capture_token)
        with (patch("personalcontext.ingest.deletion.preview.snapshot.authorize_mutation", side_effect=self.authorize),
              patch("personalcontext.ingest.deletion.preview.snapshot.supported_tables", return_value=True)):
            result = await self.writer.submit(partial(snapshot, token="synthetic", csrf="synthetic", event_id="test", scope="event",
                                                      latch=latch, epoch=0))
        self.assertEqual(result.value, {"scope": "event", "events": 0, "contents": 0, "jobs": 0})
        self.assertTrue(await self.writer.submit(partial(token_unchanged, token=token)))

    async def test_triggered_ledger_and_metadata_writes_are_denied(self):
        await self.prepare()
        latch = CaptureLatch()
        for table in ("events", "app_metadata"):
            with self.subTest(table=table):
                sql = f"CREATE TRIGGER synthetic AFTER UPDATE ON owner_sessions BEGIN UPDATE {table} SET value=value+1; END"
                await self.writer.submit(lambda db, statement=sql: db.execute(statement))
                token = await self.writer.submit(capture_token)
                with (patch("personalcontext.ingest.deletion.preview.snapshot.authorize_mutation", side_effect=self.authorize),
                      self.assertRaises(sqlite3.DatabaseError)):
                    await self.writer.submit(partial(snapshot, token="synthetic", csrf="synthetic", event_id="test", scope="event",
                                                     latch=latch, epoch=0))
                self.assertTrue(await self.writer.submit(partial(token_unchanged, token=token)))
                await self.writer.submit(lambda db: db.execute("DROP TRIGGER synthetic"))
