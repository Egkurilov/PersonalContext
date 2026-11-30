"""SQLite WAL prerequisites for a future off-writer deletion scan."""

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path


class ReconciliationSnapshotSqliteTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows SQLite file sharing is required")
    def test_open_database_cannot_be_replaced_by_ordinary_file_rename(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            replacement = Path(directory) / "replacement.db"
            with closing(sqlite3.connect(path)) as writer:
                writer.execute("PRAGMA journal_mode=WAL")
                writer.execute("CREATE TABLE events (id INTEGER PRIMARY KEY)")
                writer.commit()
                with closing(sqlite3.connect(replacement)) as other:
                    other.execute("CREATE TABLE events (id INTEGER PRIMARY KEY)")
                    other.commit()
                with self.assertRaises(OSError):
                    os.replace(replacement, path)
                self.assertEqual(writer.execute("SELECT count(*) FROM events").fetchone(), (0,))
            self.assertTrue(replacement.exists())

    def test_closing_snapshot_reveals_concurrent_commit_before_writer_unlocks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            with closing(sqlite3.connect(path)) as writer, closing(sqlite3.connect(path)) as reader:
                writer.execute("PRAGMA journal_mode=WAL")
                writer.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, value TEXT)")
                writer.execute("INSERT INTO events VALUES (1, 'synthetic')")
                writer.commit()
                baseline = reader.execute("PRAGMA data_version").fetchone()[0]
                reader.execute("BEGIN")
                self.assertEqual(reader.execute("SELECT value FROM events").fetchone(), ("synthetic",))
                writer.execute("UPDATE events SET value='changed' WHERE id=1")
                writer.commit()
                self.assertEqual(reader.execute("PRAGMA data_version").fetchone()[0], baseline)
                writer.execute("BEGIN IMMEDIATE")
                reader.rollback()
                self.assertNotEqual(reader.execute("PRAGMA data_version").fetchone()[0], baseline)
                with (closing(sqlite3.connect(path, timeout=0.05)) as competitor,
                      self.assertRaises(sqlite3.OperationalError)):
                    competitor.execute("INSERT INTO events VALUES (2, 'other')")
                writer.rollback()

    def test_rolled_back_write_does_not_invalidate_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            with closing(sqlite3.connect(path)) as writer, closing(sqlite3.connect(path)) as reader:
                writer.execute("PRAGMA journal_mode=WAL")
                writer.execute("CREATE TABLE events (id INTEGER PRIMARY KEY)")
                writer.commit()
                baseline = reader.execute("PRAGMA data_version").fetchone()[0]
                reader.execute("BEGIN")
                self.assertEqual(reader.execute("SELECT count(*) FROM events").fetchone(), (0,))
                writer.execute("INSERT INTO events VALUES (1)")
                writer.rollback()
                writer.execute("BEGIN IMMEDIATE")
                reader.rollback()
                self.assertEqual(reader.execute("PRAGMA data_version").fetchone()[0], baseline)
                writer.rollback()

    def test_commit_between_baseline_and_first_read_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            with closing(sqlite3.connect(path)) as writer, closing(sqlite3.connect(path)) as reader:
                writer.execute("PRAGMA journal_mode=WAL")
                writer.execute("CREATE TABLE events (id INTEGER PRIMARY KEY)")
                writer.commit()
                baseline = reader.execute("PRAGMA data_version").fetchone()[0]
                writer.execute("INSERT INTO events VALUES (1)")
                writer.commit()
                reader.execute("BEGIN")
                self.assertEqual(reader.execute("SELECT count(*) FROM events").fetchone(), (1,))
                writer.execute("BEGIN IMMEDIATE")
                reader.rollback()
                self.assertNotEqual(reader.execute("PRAGMA data_version").fetchone()[0], baseline)
                writer.rollback()
