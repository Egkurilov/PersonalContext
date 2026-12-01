"""Synthetic restores serialize publication with authenticated deletion markers."""

import json
import os
import sqlite3
import subprocess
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
from personalcontext.ingest.deletion.store_guard import protected_store
from personalcontext.storage.backup import backup_database
from personalcontext.storage.initialize import initialize_database
from personalcontext.storage.restore import restore_backup
from personalcontext.storage.restore_publish import publish_snapshot


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RestorePublicationRaceTests(unittest.TestCase):
    def setUp(self):
        from test_tls_file_acl import protect_fixture

        self.directory = tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"])
        self.addCleanup(self.directory.cleanup)
        self.parent = Path(self.directory.name)
        environment = patch.dict(os.environ, {"LOCALAPPDATA": str(self.parent)})
        environment.start()
        self.addCleanup(environment.stop)
        self.journal = self.parent / "PersonalContext" / "data" / "deletion"
        self.journal.mkdir(parents=True)
        protect_fixture(self.parent, self.journal.parent.parent, self.journal.parent, self.journal)
        initialize_store(self.journal)
        generation = load_store(self.journal)[1].generation.hex()
        path = self.parent / "synthetic.db"
        initialize_database(path)
        device, self.source, self.event = (str(uuid.uuid4()) for _ in range(3))
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("INSERT INTO app_metadata(key,value) VALUES ('deletion:journal_generation',?)", (generation,))
            db.execute("INSERT INTO devices(device_id,token_hash,scope_mask,created_at) VALUES (?,?,1,1)", (device, b'x' * 32))
            db.execute("INSERT INTO sources VALUES (?,?,?,0,1,1,1)", (self.source, device, "browser"))
            job = "event:" + self.event
            db.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,'event.normalize.v1','pending')", (job,))
            db.execute("INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,kind,started_at,"
                       "observed_at,timezone,granularity,quality,policy_version,consent_scope,payload_json,"
                       "provenance_json,received_at,expires_at,job_key) VALUES (?,?,?,?,?,'web_visit',"
                       "'2026-01-01T00:00:00Z','2026-01-01T00:00:00Z','UTC','point','measured',"
                       "1,'metadata','{}','{}',1,4102444800,?)", (self.event, device, self.source, "synthetic-key", b'a' * 32, job))
            db.commit()
            self.backup = backup_database(db, path)

    def mark(self):
        return append_identity(self.journal, self.event, self.source, "synthetic-key")

    def test_marker_cannot_be_committed_between_reconciliation_and_publication(self):
        destination = self.parent / "restored.db"
        def concurrent_marker(path, data, *, before_publish):
            with self.assertRaises(ValueError):
                self.mark()
            code = ("import json,sys\nfrom pathlib import Path\n"
                    "from personalcontext.ingest.deletion.store import append_identity\n"
                    "root,event,source=json.load(sys.stdin)\n"
                    "try: append_identity(Path(root),event,source,'synthetic-key')\n"
                    "except ValueError: print('blocked')\nelse: print('appended')\n")
            child = subprocess.run([sys.executable, "-c", code], input=json.dumps([str(self.journal), self.event, self.source]),
                                   capture_output=True, text=True, timeout=20, check=False)
            self.assertEqual((child.returncode, child.stdout.strip()), (0, "blocked"))
            publish_snapshot(path, data, before_publish=before_publish)
        with patch("personalcontext.storage.restore.publish_snapshot", side_effect=concurrent_marker):
            restore_backup(self.backup, destination)
        with closing(sqlite3.connect(destination)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 1)
        self.assertEqual(self.mark().count, 1)
        second = self.parent / "restored-after-delete.db"
        restore_backup(self.backup, second)
        with closing(sqlite3.connect(second)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)

    def test_failed_publication_releases_journal_and_preserves_no_target(self):
        destination = self.parent / "failed.db"
        with patch("personalcontext.storage.restore.publish_snapshot", side_effect=OSError("synthetic")), self.assertRaises(OSError):
            restore_backup(self.backup, destination)
        self.assertFalse(destination.exists())
        self.assertEqual(self.mark().count, 1)

    def test_existing_journal_writer_prevents_publication(self):
        destination = self.parent / "contended.db"
        with protected_store(self.journal), self.assertRaises(sqlite3.DatabaseError):
            restore_backup(self.backup, destination)
        self.assertFalse(destination.exists())
        restore_backup(self.backup, destination)
        self.assertTrue(destination.exists())

    def test_reconciliation_failure_releases_guard(self):
        destination = self.parent / "reconcile-failure.db"
        with patch("personalcontext.storage.restore_journal._reconcile_locked", side_effect=ValueError("synthetic")), \
             self.assertRaises(sqlite3.DatabaseError):
            restore_backup(self.backup, destination)
        self.assertFalse(destination.exists())
        self.assertEqual(self.mark().count, 1)
