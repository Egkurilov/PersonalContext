"""Synthetic content storage must be bounded and tied to an event."""

import hashlib
import sqlite3
import tempfile
import unittest
import uuid
from contextlib import closing
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL

from personalcontext.storage.initialize import initialize_database


class ContentLedgerMigrationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "synthetic.db"
        initialize_database(self.path)

    def tearDown(self):
        self.directory.cleanup()

    def insert_event(self, db):
        device, source, event = (str(uuid.uuid4()) for _ in range(3))
        job = "event:" + event
        db.execute("INSERT INTO devices(device_id,token_hash,scope_mask,created_at) VALUES (?,?,1,1)", (device, b"x" * 32))
        db.execute("INSERT INTO sources VALUES (?,?,?,0,1,1,1)", (source, device, "browser"))
        db.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,'event.normalize.v1','pending')", (job,))
        db.execute("INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,kind,started_at,"
                   "observed_at,timezone,granularity,quality,policy_version,consent_scope,payload_json,"
                   "provenance_json,received_at,expires_at,job_key) VALUES (?,?,?,?,?,'web_visit',"
                   "'2026-01-01T00:00:00Z','2026-01-01T00:00:00Z','UTC','point','measured',1,"
                   "'metadata','{}','{}',1,99999999,?)", (event, device, source, "synthetic", b"a" * 32, job))
        return event

    def test_foreign_key_cascade_bounds_and_downgrade_refusal(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            event = self.insert_event(db)
            body = "Synthetic article"
            row = (event, body, hashlib.sha256(body.encode()).digest(), 1, 2592001, 1)
            db.execute("INSERT INTO contents(event_id,body,body_hash,received_at,expires_at,policy_version) "
                       "VALUES (?,?,?,?,?,?)", row)
            db.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO contents(event_id,body,body_hash,received_at,expires_at,policy_version) "
                           "VALUES (?,?,?,?,?,?)", (str(uuid.uuid4()), body, b"b" * 32, 1, 2, 1))
            db.rollback()
            config = Config()
            config.set_main_option("script_location", str(Path("src/personalcontext/migrations").resolve()))
            config.set_main_option("sqlalchemy.url", URL.create("sqlite", database=str(self.path)).render_as_string().replace("%", "%%"))
            with self.assertRaises(RuntimeError):
                command.downgrade(config, "0020")
            db.execute("DELETE FROM events WHERE event_id=?", (event,))
            db.commit()
            self.assertEqual(db.execute("SELECT count(*) FROM contents").fetchone(), (0,))

    def test_content_cannot_outlive_30_days_or_exceed_16_kib(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            event = self.insert_event(db)
            for body, expiry in (("x" * 16385, 2), ("synthetic", 2592002), ("synthetic", 1)):
                with self.subTest(expiry=expiry, length=len(body)), self.assertRaises(sqlite3.IntegrityError):
                    db.execute("INSERT INTO contents(event_id,body,body_hash,received_at,expires_at,policy_version) "
                               "VALUES (?,?,?,?,?,?)", (event, body, b"b" * 32, 1, expiry, 1))
