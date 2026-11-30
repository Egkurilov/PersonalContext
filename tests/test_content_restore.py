"""Synthetic content suppression survives restore without deleting metadata."""

import hashlib
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import test_content_ledger_migration as fixture
from test_tls_file_acl import protect_fixture

from personalcontext.ingest.deletion.content_store import append_content_identity
from personalcontext.ingest.deletion.store import (
    append_identity,
    initialize_store,
    load_store,
)
from personalcontext.storage.backup import backup_database
from personalcontext.storage.initialize import initialize_database
from personalcontext.storage.restore import restore_backup


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ContentRestoreTests(unittest.TestCase):
    def test_content_marker_preserves_parent_on_restore(self):
        self._exercise_restore(expired=False)

    def test_unmarked_expired_content_rejects_restore(self):
        self._exercise_restore(expired=True)

    def test_event_marker_removes_content_and_parent_on_restore(self):
        self._exercise_restore(expired=False, event_marker=True)

    def test_metadata_only_parent_cannot_restore_unmarked_content(self):
        self._exercise_restore(expired=False, metadata_only=True)

    def test_content_marker_removes_content_even_if_parent_has_metadata_scope(self):
        self._exercise_restore(expired=False, metadata_only=True, marked_metadata=True)

    def test_unmarked_text_and_ocr_content_restore(self):
        for scope in ("text", "ocr"):
            with self.subTest(scope=scope):
                self._exercise_restore(expired=False, preserve_scope=scope)

    def _exercise_restore(self, *, expired, event_marker=False, metadata_only=False, marked_metadata=False, preserve_scope=None):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as temporary, patch.dict(os.environ, {"LOCALAPPDATA": temporary}):
            parent = Path(temporary)
            journal = parent / "PersonalContext" / "data" / "deletion"
            journal.mkdir(parents=True)
            protect_fixture(parent, journal.parent.parent, journal.parent, journal)
            initialize_store(journal)
            generation = load_store(journal)[1].generation.hex()
            path = parent / "context.db"
            initialize_database(path)
            now = int(time.time())
            with closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                event = fixture.ContentLedgerMigrationTests.insert_event(self, db)
                db.execute("UPDATE events SET expires_at=4102444800")
                if not metadata_only:
                    db.execute("UPDATE events SET consent_scope=?", (preserve_scope or "text",))
                db.execute("INSERT INTO app_metadata(key,value) VALUES ('deletion:journal_generation',?)", (generation,))
                body = "Synthetic article"
                expiry = now - 1 if expired else now + 600
                db.execute("INSERT INTO contents VALUES (?,?,?,?,?,?)", (event, body, hashlib.sha256(body.encode()).digest(), now - 1000, expiry, 1))
                source, source_key = db.execute("SELECT source_id,source_event_key FROM events WHERE event_id=?", (event,)).fetchone()
                db.commit()
                backup = backup_database(db, path)
            destination = parent / "restored.db"
            if expired or (metadata_only and not marked_metadata):
                with self.assertRaises(sqlite3.DatabaseError):
                    restore_backup(backup, destination)
                self.assertFalse(destination.exists())
                return
            if not preserve_scope:
                if event_marker:
                    append_identity(journal, event, source, source_key)
                else:
                    append_content_identity(journal, event, source, source_key, expected_generation=generation)
            restore_backup(backup, destination)
            with closing(sqlite3.connect(destination)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM contents").fetchone(), (1 if preserve_scope else 0,))
                self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone(), (0 if event_marker else 1,))
                self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone(), (0 if event_marker else 1,))
                self.assertEqual(db.execute("SELECT paused FROM capture_policy").fetchone(), (1,))
                self.assertIsNone(db.execute("SELECT 1 FROM owner_sessions").fetchone())
