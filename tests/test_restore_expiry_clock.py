"""Synthetic clock observations must fail closed before snapshot publication."""

import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from personalcontext.storage.restore_expiry import RestoreExpiryGuard


class RestoreExpiryClockTests(unittest.TestCase):
    def test_requires_an_isolated_committed_snapshot(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE events(expires_at INTEGER)")
            db.execute("INSERT INTO events VALUES (1000)")
            with patch.object(RestoreExpiryGuard, "_sample", return_value=(100.0, 10.0)), self.assertRaises(sqlite3.DatabaseError):
                RestoreExpiryGuard(db, has_contents=False)
            db.rollback()
            db.execute("ATTACH DATABASE ':memory:' AS other")
            with self.assertRaises(sqlite3.DatabaseError):
                RestoreExpiryGuard(db, has_contents=False)

    def test_expiry_snapshot_is_read_only_and_tampering_is_rejected(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE events(expires_at INTEGER)")
            db.execute("INSERT INTO events VALUES (1000)")
            db.commit()
            with patch.object(RestoreExpiryGuard, "_sample", side_effect=[(100.0, 10.0), (101.0, 11.0)]):
                guard = RestoreExpiryGuard(db, has_contents=False)
                with self.assertRaises(sqlite3.OperationalError):
                    db.execute("UPDATE events SET expires_at=2000")
                db.execute("PRAGMA query_only=OFF")
                db.execute("UPDATE events SET expires_at=2000")
                db.commit()
                db.execute("PRAGMA query_only=ON")
                with self.assertRaises(sqlite3.DatabaseError):
                    guard.check()

    def test_schema_change_or_disabled_read_only_is_rejected(self):
        for change in (False, True):
            with self.subTest(schema_change=change), closing(sqlite3.connect(":memory:")) as db:
                db.execute("CREATE TABLE events(expires_at INTEGER)")
                with patch.object(RestoreExpiryGuard, "_sample", side_effect=[(100.0, 10.0), (101.0, 11.0)]):
                    guard = RestoreExpiryGuard(db, has_contents=False)
                    db.execute("PRAGMA query_only=OFF")
                    if change:
                        db.execute("CREATE TABLE unexpected(value INTEGER)")
                        db.execute("PRAGMA query_only=ON")
                    with self.assertRaises(sqlite3.DatabaseError):
                        guard.check()

    def test_final_expiry_check_does_not_rescan_records(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE events(expires_at INTEGER)")
            db.execute("INSERT INTO events VALUES (110)")
            db.commit()
            with patch.object(RestoreExpiryGuard, "_sample", side_effect=[(100.0, 10.0), (101.0, 11.0)]):
                guard = RestoreExpiryGuard(db, has_contents=False)
                queries = []
                db.set_trace_callback(queries.append)
                guard.check()
                self.assertFalse(any("FROM events" in query for query in queries))

    def test_slow_wall_clock_cannot_extend_retention(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE events(expires_at INTEGER)")
            db.execute("INSERT INTO events VALUES (110)")
            db.commit()
            with patch.object(RestoreExpiryGuard, "_sample", side_effect=[(100.0, 10.0), (109.0, 21.0)]):
                guard = RestoreExpiryGuard(db, has_contents=False)
                with self.assertRaises(sqlite3.DatabaseError):
                    guard.check()

    def test_backwards_or_discontinuous_clock_denies(self):
        cases = [((100.0, 10.0), (99.0, 11.0)), ((100.0, 10.0), (101.0, 9.0)),
                 ((100.0, 10.0), (120.0, 11.0))]
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE events(expires_at INTEGER)")
            for samples in cases:
                with self.subTest(samples=samples), patch.object(RestoreExpiryGuard, "_sample", side_effect=samples):
                    guard = RestoreExpiryGuard(db, has_contents=False)
                    with self.assertRaises(sqlite3.DatabaseError):
                        guard.check()
