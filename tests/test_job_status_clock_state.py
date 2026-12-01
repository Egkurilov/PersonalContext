"""Malformed or rolled-back status clock state must fail closed."""

import sqlite3
import unittest
from contextlib import closing

from personalcontext.jobs.status_clock import StatusClockError, observe_status_time


class StatusClockStateTests(unittest.TestCase):
    def test_state_is_transactional_and_rejects_corruption(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("CREATE TABLE app_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            connection.execute("BEGIN IMMEDIATE")
            observe_status_time(connection, 100)
            connection.commit()
            for value in ("", "0100", "-1", "1.0", "9" * 17, "\u0661"):
                connection.execute("UPDATE app_metadata SET value=?", (value,))
                connection.commit()
                connection.execute("BEGIN IMMEDIATE")
                with self.assertRaises(StatusClockError):
                    observe_status_time(connection, 200)
                connection.rollback()
            connection.execute("UPDATE app_metadata SET value='100'")
            connection.commit()
            connection.execute("BEGIN IMMEDIATE")
            with self.assertRaises(StatusClockError):
                observe_status_time(connection, 99)
            connection.rollback()
            connection.execute("BEGIN IMMEDIATE")
            observe_status_time(connection, 200)
            connection.rollback()
            self.assertEqual(connection.execute("SELECT value FROM app_metadata").fetchone()[0], "100")
