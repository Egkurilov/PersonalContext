"""Retry audit upgrades preserve history and never discard it on downgrade."""

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL

from personalcontext.audit.record import record_audit
from personalcontext.storage.initialize import initialize_database


class RetryAuditMigrationTests(unittest.TestCase):
    def config(self, path):
        config = Config()
        config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "src/personalcontext/migrations"))
        config.set_main_option("sqlalchemy.url", URL.create("sqlite", database=str(path)).render_as_string().replace("%", "%%"))
        return config

    def test_retry_history_blocks_downgrade(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT version_num FROM alembic_version").fetchone(), ("0021",))
                connection.execute("BEGIN IMMEDIATE")
                record_audit(connection, "job_retry", "owner", 1000)
                connection.commit()
            with self.assertRaisesRegex(RuntimeError, "audit history"):
                command.downgrade(self.config(path), "0019")
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT event_type FROM security_audit").fetchall(), [("job_retry",)])
                self.assertEqual(connection.execute("SELECT version_num FROM alembic_version").fetchone(), ("0021",))
                self.assertIsNotNone(connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='contents'").fetchone())

    @unittest.skipUnless(sys.platform == "win32", "Windows DPAPI backup is required")
    def test_upgrade_from_0019_preserves_history_and_creates_backup(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, path = Path(directory), Path(directory) / "synthetic.db"
            protect_fixture(parent)
            initialize_database(path)
            command.downgrade(self.config(path), "0019")
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("BEGIN IMMEDIATE")
                record_audit(connection, "event_delete", "owner", 1000)
                connection.commit()
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT version_num FROM alembic_version").fetchone(), ("0021",))
                self.assertEqual(connection.execute("SELECT event_type FROM security_audit").fetchall(), [("event_delete",)])
            self.assertEqual(len(list(parent.glob("synthetic.db.*.dpapi"))), 1)
