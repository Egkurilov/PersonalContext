"""Deletion audit categories preserve history and reject unsafe downgrade."""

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
from personalcontext.storage.restore_security import reset_restored_access


class DeletionAuditMigrationTests(unittest.TestCase):
    def test_categories_restore_and_downgrade_protect_audit_history(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "context.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT version_num FROM alembic_version").fetchone(), ("0021",))
                connection.execute("BEGIN IMMEDIATE")
                record_audit(connection, "event_delete", "owner", 1000)
                record_audit(connection, "deletion_recovery", "system", 1001)
                connection.commit()
                self.assertEqual(connection.execute("SELECT event_type,actor FROM security_audit ORDER BY id").fetchall(),
                                 [("event_delete", "owner"), ("deletion_recovery", "system")])
                connection.execute("BEGIN IMMEDIATE")
                reset_restored_access(connection)
                connection.rollback()
            config = Config()
            config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "src/personalcontext/migrations"))
            config.set_main_option("sqlalchemy.url", URL.create("sqlite", database=str(path)).render_as_string().replace("%", "%%"))
            with self.assertRaisesRegex(RuntimeError, "audit history"):
                command.downgrade(config, "0018")
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM security_audit").fetchone()[0], 2)

    @unittest.skipUnless(sys.platform == "win32", "Windows DPAPI backup is required")
    def test_upgrade_from_0018_preserves_audit_and_creates_backup(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, path = Path(directory), Path(directory) / "context.db"
            protect_fixture(parent)
            initialize_database(path)
            config = Config()
            config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "src/personalcontext/migrations"))
            config.set_main_option("sqlalchemy.url", URL.create("sqlite", database=str(path)).render_as_string().replace("%", "%%"))
            command.downgrade(config, "0018")
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("BEGIN IMMEDIATE")
                record_audit(connection, "policy_pause", "owner", 1000)
                connection.commit()
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT version_num FROM alembic_version").fetchone(), ("0021",))
                self.assertEqual(connection.execute("SELECT event_type FROM security_audit").fetchall(), [("policy_pause",)])
            self.assertEqual(len(list(parent.glob("context.db.*.dpapi"))), 1)
