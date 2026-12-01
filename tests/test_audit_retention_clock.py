"""Persist only observed cleanup time; synthetic audit records remain private."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from personalcontext.app import create_app
from personalcontext.audit.record import RETENTION
from personalcontext.audit.retention import prune_audit
from personalcontext.storage.initialize import initialize_database


class AuditRetentionClockTests(unittest.TestCase):
    def test_observed_rollback_refuses_app_startup(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("INSERT INTO app_metadata(key,value) VALUES ('audit.retention.clock.v1',?)",
                                   (str(2**53 - 1),))
                connection.commit()
            with self.assertRaisesRegex(ValueError, "clock"), TestClient(create_app(path)):
                pass

    def test_restart_with_observed_rollback_rejects_before_deleting(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("INSERT INTO security_audit(event_type,actor,status,occurred_at,correlation_id) "
                                   "VALUES ('owner_login','owner','success',100,?)", ("0" * 36,))
                connection.commit()
                self.assertEqual(prune_audit(connection, RETENTION + 100), 0)
                connection.commit()
            with closing(sqlite3.connect(path)) as connection:
                with self.assertRaisesRegex(ValueError, "clock"):
                    prune_audit(connection, RETENTION + 99)
                connection.rollback()
                self.assertEqual(connection.execute("SELECT count(*) FROM security_audit").fetchone(), (1,))
                self.assertEqual(prune_audit(connection, RETENTION + 101), 1)
                connection.commit()

    def test_invalid_watermark_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("INSERT INTO app_metadata(key,value) VALUES ('audit.retention.clock.v1','invalid')")
                connection.execute("INSERT INTO security_audit(event_type,actor,status,occurred_at,correlation_id) "
                                   "VALUES ('owner_login','owner','success',1,?)", ("0" * 36,))
                connection.commit()
                with self.assertRaisesRegex(ValueError, "clock"):
                    prune_audit(connection, RETENTION + 2)
                connection.rollback()
                self.assertEqual(connection.execute("SELECT count(*) FROM security_audit").fetchone(), (1,))

    def test_rollback_keeps_watermark_and_audit_atomic(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("INSERT INTO security_audit(event_type,actor,status,occurred_at,correlation_id) "
                                   "VALUES ('owner_login','owner','success',1,?)", ("0" * 36,))
                connection.commit()
                self.assertEqual(prune_audit(connection, RETENTION + 2), 1)
                connection.rollback()
                self.assertEqual(connection.execute("SELECT count(*) FROM security_audit").fetchone(), (1,))
                self.assertEqual(connection.execute("SELECT count(*) FROM app_metadata WHERE key='audit.retention.clock.v1'").fetchone(), (0,))
