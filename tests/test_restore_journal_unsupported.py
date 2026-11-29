"""Unknown derived or orphaned records cannot bypass restore reconciliation."""

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from personalcontext.ingest.deletion.store import initialize_store, load_store
from personalcontext.storage.backup import backup_database
from personalcontext.storage.initialize import initialize_database
from personalcontext.storage.restore import restore_backup


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RestoreJournalUnsupportedTests(unittest.TestCase):
    def test_unknown_derived_tables_and_orphan_jobs_fail_closed(self):
        from test_tls_file_acl import protect_fixture

        for change in ("CREATE TABLE unknown_derived(id TEXT)",
                       "INSERT INTO jobs(idempotency_key,kind,status) VALUES ('event:orphan','event.normalize.v1','pending')",
                       "INSERT INTO jobs(idempotency_key,kind,status) VALUES ('unknown','unknown','pending')"):
            with (self.subTest(change=change), tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as temporary,
                  patch.dict(os.environ, {"LOCALAPPDATA": temporary})):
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
                    db.execute(change)
                    db.commit()
                    backup = backup_database(db, path)
                destination = parent / "restored.db"
                with self.assertRaisesRegex(sqlite3.DatabaseError, "deletion reconciliation"):
                    restore_backup(backup, destination)
                self.assertFalse(destination.exists())
