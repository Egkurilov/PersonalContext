"""A revision 0018 backup still reconciles against its current journal."""

import os
import sqlite3
import sys
import tempfile
import time
import unittest
import uuid
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL

from personalcontext.audit.record import record_audit
from personalcontext.ingest.deletion.store import (
    append_identity,
    initialize_store,
    load_store,
)
from personalcontext.storage.backup import backup_database
from personalcontext.storage.initialize import initialize_database
from personalcontext.storage.restore import restore_backup


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RestoreDeletionV18Tests(unittest.TestCase):
    def test_old_backup_reconciles_then_upgrades(self):
        self.check_revision("0018")

    def test_0019_backup_reconciles_then_upgrades(self):
        self.check_revision("0019")

    def test_0020_backup_preserves_retry_audit(self):
        self.check_revision("0020")

    def check_revision(self, revision):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory, \
                patch.dict(os.environ, {"LOCALAPPDATA": directory}):
            parent = Path(directory)
            journal = parent / "PersonalContext" / "data" / "deletion"
            journal.mkdir(parents=True)
            protect_fixture(parent, journal.parent.parent, journal.parent, journal)
            initialize_store(journal)
            generation = load_store(journal)[1].generation.hex()
            path = parent / "context.db"
            initialize_database(path)
            config = Config()
            config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "src/personalcontext/migrations"))
            config.set_main_option("sqlalchemy.url", URL.create("sqlite", database=str(path)).render_as_string().replace("%", "%%"))
            command.downgrade(config, revision)
            device, source, event = (str(uuid.uuid4()) for _ in range(3))
            with closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("INSERT INTO app_metadata(key,value) VALUES ('deletion:journal_generation',?)", (generation,))
                db.execute("INSERT INTO devices(device_id,token_hash,scope_mask,created_at) VALUES (?,?,1,1)", (device, b'x' * 32))
                db.execute("INSERT INTO sources VALUES (?,?,?,0,1,1,1)", (source, device, "browser"))
                job = "event:" + event
                db.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,'event.normalize.v1','pending')", (job,))
                db.execute("INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,kind,started_at,"
                           "observed_at,timezone,granularity,quality,policy_version,consent_scope,payload_json,"
                           "provenance_json,received_at,expires_at,job_key) VALUES (?,?,?,?,?,'web_visit',"
                           "'2026-01-01T00:00:00Z','2026-01-01T00:00:00Z','UTC','point','measured',1,"
                           "'metadata','{}','{}',1,4102444800,?)", (event, device, source, "synthetic-key", b'a' * 32, job))
                if revision == "0020":
                    record_audit(db, "job_retry", "owner", int(time.time()))
                db.commit()
                backup = backup_database(db, path)
                db.execute("UPDATE jobs SET status='running',attempts=1,lease_token=?,lease_until=?", (uuid.uuid4().hex, 2**40))
                db.commit()
                running_backup = backup_database(db, path)
            append_identity(journal, event, source, "synthetic-key")
            running_destination = parent / "restored-running.db"
            restore_backup(running_backup, running_destination)
            with closing(sqlite3.connect(running_destination)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone(), (0,))
                self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone(), (0,))
                if revision == "0020":
                    self.assertEqual(db.execute("SELECT count(*) FROM security_audit WHERE event_type='job_retry'").fetchone(), (1,))
            destination = parent / "restored.db"
            restore_backup(backup, destination)
            with closing(sqlite3.connect(destination)) as db:
                self.assertEqual(db.execute("SELECT version_num FROM alembic_version").fetchone(), (revision,))
                self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone(), (0,))
                self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone(), (0,))
            initialize_database(destination)
            with closing(sqlite3.connect(destination)) as db:
                self.assertEqual(db.execute("SELECT version_num FROM alembic_version").fetchone(), ("0020",))
                self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone(), (0,))
