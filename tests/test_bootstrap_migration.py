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

from personalcontext.auth.owner_store import find_owner_hash, insert_owner_hash
from personalcontext.auth.password_hash import hash_password, verify_password
from personalcontext.storage.initialize import initialize_database
from personalcontext.storage.restore import restore_backup


@unittest.skipUnless(sys.platform == "win32", "DPAPI backup requires Windows")
class BootstrapMigrationTests(unittest.TestCase):
    def test_upgrade_preserves_owner_and_backup_restores_previous_schema(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            protect_fixture(Path(directory))
            path = Path(directory) / "context.db"
            initialize_database(path)
            config = Config()
            config.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "src/personalcontext/migrations"))
            url = URL.create("sqlite", database=str(path)).render_as_string(hide_password=False)
            config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
            command.downgrade(config, "0003")
            candidate = "synthetic migration candidate"
            with closing(sqlite3.connect(path)) as connection:
                self.assertTrue(insert_owner_hash(connection, hash_password(candidate)))
                connection.commit()
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT version_num FROM alembic_version").fetchone()[0], "0020")
                self.assertTrue(verify_password(find_owner_hash(connection), candidate))
                self.assertEqual(connection.execute("SELECT count(*) FROM bootstrap_codes").fetchone()[0], 0)
            backups = list(path.parent.glob("context.db.*.dpapi"))
            self.assertEqual(len(backups), 1)
            restored = path.parent / "restored.db"
            restore_backup(backups[0], restored)
            with closing(sqlite3.connect(restored)) as connection:
                self.assertEqual(connection.execute("SELECT version_num FROM alembic_version").fetchone()[0], "0003")
                self.assertIsNone(find_owner_hash(connection))
