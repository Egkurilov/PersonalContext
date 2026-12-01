"""Backups must use the current authenticated deletion journal."""

import os
import sqlite3
import sys
import tempfile
import unittest
import uuid
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from personalcontext.ingest.deletion.store import (
    append_identity,
    initialize_store,
    load_store,
)
from personalcontext.storage.backup import backup_database
from personalcontext.storage.initialize import initialize_database
from personalcontext.storage.restore import restore_backup


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RestoreJournalTests(unittest.TestCase):
    def test_old_backup_reconciles_marked_event_and_preserves_other_event(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as temporary, patch.dict(os.environ, {"LOCALAPPDATA": temporary}):
            parent = Path(temporary)
            journal = parent / "PersonalContext" / "data" / "deletion"
            journal.mkdir(parents=True)
            protect_fixture(parent, journal.parent.parent, journal.parent, journal)
            initialize_store(journal)
            generation = load_store(journal)[1].generation.hex()
            path = parent / "context.db"
            initialize_database(path)
            device, source, marked, kept = (str(uuid.uuid4()) for _ in range(4))
            with closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("INSERT INTO app_metadata(key,value) VALUES ('deletion:journal_generation',?)", (generation,))
                db.execute("INSERT INTO devices(device_id,token_hash,scope_mask,created_at) VALUES (?,?,1,1)", (device, b'x' * 32))
                db.execute("INSERT INTO sources VALUES (?,?,?,0,1,1,1)", (source, device, "browser"))
                for event, source_key in ((marked, "synthetic-first"), (kept, "synthetic-second")):
                    job = "event:" + event
                    db.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,'event.normalize.v1','pending')", (job,))
                    db.execute("INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,kind,started_at,"
                               "observed_at,timezone,granularity,quality,policy_version,consent_scope,payload_json,"
                               "provenance_json,received_at,expires_at,job_key) VALUES (?,?,?,?,?,'web_visit',"
                               "'2026-01-01T00:00:00Z','2026-01-01T00:00:00Z','UTC','point','measured',1,"
                               "'metadata','{}','{}',1,4102444800,?)", (event, device, source, source_key, b'a' * 32, job))
                db.commit()
                backup = backup_database(db, path)
            append_identity(journal, marked, source, "synthetic-first")
            destination = parent / "restored.db"
            restore_backup(backup, destination)
            with closing(sqlite3.connect(destination)) as db:
                self.assertEqual(db.execute("SELECT event_id FROM events").fetchall(), [(kept,)])
                self.assertEqual(db.execute("SELECT idempotency_key FROM jobs").fetchall(), [("event:" + kept,)])
                self.assertEqual(db.execute("SELECT paused FROM capture_policy").fetchone(), (1,))
                self.assertIsNone(db.execute("SELECT 1 FROM owner_sessions").fetchone())
            self.assertEqual(load_store(journal)[1].count, 1)

    def test_empty_backup_cannot_restore_with_wrong_or_missing_journal(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as temporary, patch.dict(os.environ, {"LOCALAPPDATA": temporary}):
            parent = Path(temporary)
            journal = parent / "PersonalContext" / "data" / "deletion"
            journal.mkdir(parents=True)
            protect_fixture(parent, journal.parent.parent, journal.parent, journal)
            initialize_store(journal)
            path = parent / "context.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as db:
                db.execute("INSERT INTO app_metadata(key,value) VALUES ('deletion:journal_generation',?)", ("a" * 32,))
                db.commit()
                backup = backup_database(db, path)
            destination = parent / "restored.db"
            with self.assertRaisesRegex(sqlite3.DatabaseError, "deletion reconciliation"):
                restore_backup(backup, destination)
            self.assertFalse(destination.exists())
            other = parent / "other"
            other.mkdir()
            missing = other / "restored.db"
            with patch.dict(os.environ, {"LOCALAPPDATA": str(other)}), \
                    self.assertRaisesRegex(sqlite3.DatabaseError, "deletion reconciliation"):
                restore_backup(backup, missing)
            self.assertFalse(missing.exists())

    def test_old_empty_backup_keeps_later_deletion_marker(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as temporary, patch.dict(os.environ, {"LOCALAPPDATA": temporary}):
            parent = Path(temporary)
            journal = parent / "PersonalContext" / "data" / "deletion"
            journal.mkdir(parents=True)
            protect_fixture(parent, journal.parent.parent, journal.parent, journal)
            initialize_store(journal)
            generation = load_store(journal)[1].generation.hex()
            path = parent / "context.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as db:
                db.execute("INSERT INTO app_metadata(key,value) VALUES ('deletion:journal_generation',?)", (generation,))
                db.commit()
                backup = backup_database(db, path)
            append_identity(journal, str(uuid.uuid4()), str(uuid.uuid4()), "synthetic-key")
            destination = parent / "restored.db"
            restore_backup(backup, destination)
            with closing(sqlite3.connect(destination)) as db:
                self.assertEqual(db.execute("SELECT value FROM app_metadata WHERE key='deletion:journal_generation'").fetchone(),
                                 (generation,))
                self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone(), (0,))
            self.assertEqual(load_store(journal)[1].count, 1)

