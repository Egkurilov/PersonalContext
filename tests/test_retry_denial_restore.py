"""Synthetic backup/restore preserves only the captured denial watermark."""

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from personalcontext.audit.retry_denial import record_retry_denial
from personalcontext.ingest.deletion.store import initialize_store, load_store
from personalcontext.storage.backup import backup_database
from personalcontext.storage.initialize import initialize_database
from personalcontext.storage.restore import restore_backup


@unittest.skipUnless(sys.platform == "win32", "Windows DPAPI and journal protection are required")
class RetryDenialRestoreTests(unittest.TestCase):
    def test_restored_watermark_is_bounded_but_cannot_see_newer_denials(self):
        from test_tls_file_acl import protect_fixture

        with (tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as temporary,
              patch.dict(os.environ, {"LOCALAPPDATA": temporary})):
            parent = Path(temporary)
            journal = parent / "PersonalContext" / "data" / "deletion"
            journal.mkdir(parents=True)
            protect_fixture(parent, journal.parent.parent, journal.parent, journal)
            initialize_store(journal)
            generation = load_store(journal)[1].generation.hex()
            source = parent / "synthetic.db"
            initialize_database(source)
            with closing(sqlite3.connect(source)) as db:
                db.execute("INSERT INTO app_metadata(key,value) VALUES ('deletion:journal_generation',?)", (generation,))
                db.commit()
                self.assertTrue(record_retry_denial(db, 1000))
                db.commit()
                backup = backup_database(db, source)
                self.assertTrue(record_retry_denial(db, 1060))
                db.commit()
            restored = parent / "restored.db"
            restore_backup(backup, restored)
            with closing(sqlite3.connect(restored)) as db:
                self.assertEqual(db.execute("SELECT value FROM app_metadata WHERE key='audit.job_retry.denied_at'")
                                 .fetchone(), ("1000",))
                self.assertFalse(record_retry_denial(db, 1030))
                db.commit()
                self.assertTrue(record_retry_denial(db, 1060))
                db.commit()
                rows = db.execute("SELECT actor,status,occurred_at FROM security_audit "
                                  "WHERE event_type='job_retry' ORDER BY occurred_at").fetchall()
                self.assertEqual(rows, [("anonymous", "denied", 1000), ("anonymous", "denied", 1060)])
                self.assertEqual(db.execute("SELECT paused FROM capture_policy").fetchone(), (1,))
                self.assertIsNone(db.execute("SELECT 1 FROM owner_sessions").fetchone())
            with closing(sqlite3.connect(source)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM security_audit WHERE event_type='job_retry'")
                                 .fetchone(), (2,))
