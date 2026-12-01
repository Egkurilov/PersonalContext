"""An old event-bearing backup must not silently restore deleted activity."""

import hashlib
import os
import sqlite3
import sys
import tempfile
import unittest
import uuid
from contextlib import closing
from pathlib import Path

from personalcontext.storage.backup import backup_database
from personalcontext.storage.initialize import initialize_database
from personalcontext.storage.restore import restore_backup


@unittest.skipUnless(sys.platform == "win32", "DPAPI backup requires Windows")
class RestoreEventPrivacyTests(unittest.TestCase):
    def test_event_backup_is_not_published_without_deletion_reconciliation(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "context.db"
            initialize_database(source)
            device, origin, event = (str(uuid.uuid4()) for _ in range(3))
            with closing(sqlite3.connect(source)) as connection:
                connection.execute("PRAGMA foreign_keys=ON")
                connection.execute("INSERT INTO devices(device_id,token_hash,scope_mask,created_at) VALUES (?,?,1,1)",
                                   (device, b"x" * 32))
                connection.execute("INSERT INTO sources VALUES (?,?,?,0,1,1,1)", (origin, device, "browser"))
                connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES ('synthetic-job','event.normalize.v1','pending')")
                connection.execute("INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,"
                                   "kind,started_at,observed_at,timezone,granularity,quality,policy_version,"
                                   "consent_scope,payload_json,provenance_json,received_at,expires_at,job_key) "
                                   "VALUES (?,?,?,?,?,'web_visit','2026-01-01T00:00:00Z',"
                                   "'2026-01-01T00:00:00Z','UTC','point','measured',1,'metadata',"
                                   "'{}','{}',1,2,'synthetic-job')", (event, device, origin, "synthetic-key", b"a" * 32))
                connection.commit()
                backup = backup_database(connection, source)
                original = hashlib.sha256(backup.read_bytes()).digest()
                connection.execute("DELETE FROM events")
                connection.execute("DELETE FROM jobs WHERE idempotency_key='synthetic-job'")
                connection.commit()
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
            destination = Path(directory) / "restored.db"
            with self.assertRaisesRegex(sqlite3.DatabaseError, "deletion reconciliation"):
                restore_backup(backup, destination)
            self.assertFalse(destination.exists())
            self.assertEqual(hashlib.sha256(backup.read_bytes()).digest(), original)

    def test_empty_unbound_ledger_cannot_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "context.db"
            initialize_database(source)
            with closing(sqlite3.connect(source)) as connection:
                backup = backup_database(connection, source)
            destination = Path(directory) / "restored.db"
            with self.assertRaisesRegex(sqlite3.DatabaseError, "deletion reconciliation"):
                restore_backup(backup, destination)
            self.assertFalse(destination.exists())

    def test_older_schema_without_event_ledger_still_restores(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            protect_fixture(Path(directory))
            source = Path(directory) / "legacy.db"
            with closing(sqlite3.connect(source)) as connection:
                connection.execute("CREATE TABLE alembic_version(version_num TEXT PRIMARY KEY)")
                connection.execute("INSERT INTO alembic_version VALUES ('0001')")
                connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT)")
                connection.execute("INSERT INTO app_metadata VALUES ('synthetic','retained')")
                connection.commit()
                backup = backup_database(connection, source)
            destination = Path(directory) / "restored.db"
            restore_backup(backup, destination)
            with closing(sqlite3.connect(destination)) as connection:
                self.assertEqual(connection.execute("SELECT value FROM app_metadata").fetchone()[0], "retained")
