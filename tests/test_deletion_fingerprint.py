"""Fingerprints are stable, bounded and do not expose stored synthetic data."""

import sqlite3
import unittest

from personalcontext.ingest.deletion.preview.fingerprint import fingerprint


class DeletionFingerprintTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE events(event_id TEXT PRIMARY KEY, first, second)")
        self.db.execute("CREATE TABLE contents(event_id TEXT PRIMARY KEY, body)")
        self.db.execute("INSERT INTO events VALUES ('synthetic',?,?)", ("аб", "c"))

    def test_selected_row_and_content_are_bound_with_unambiguous_types(self):
        original = fingerprint(self.db, "synthetic")
        self.assertEqual(len(original), 32)
        self.assertEqual(original, fingerprint(self.db, "synthetic"))
        self.assertIsNone(fingerprint(self.db, "missing"))
        self.db.execute("UPDATE events SET first=?,second=?", ("а", "бc"))
        self.assertNotEqual(original, fingerprint(self.db, "synthetic"))
        self.db.execute("UPDATE events SET first=?,second=?", ("аб", "c"))
        self.db.execute("INSERT INTO contents VALUES ('synthetic','Synthetic body')")
        with_content = fingerprint(self.db, "synthetic")
        self.assertNotEqual(original, with_content)
        self.db.execute("UPDATE contents SET body=?", (b"Synthetic body",))
        self.assertNotEqual(with_content, fingerprint(self.db, "synthetic"))

    def test_oversized_and_unsupported_values_fail_closed(self):
        self.db.execute("UPDATE events SET first=?", ("x" * 1_048_576,))
        self.db.execute("INSERT INTO contents VALUES ('synthetic',?)", ("y" * 16_384,))
        self.assertEqual(len(fingerprint(self.db, "synthetic")), 32)
        self.db.execute("UPDATE events SET first=?", ("x" * (1_048_576 + 1),))
        with self.assertRaises(ValueError):
            fingerprint(self.db, "synthetic")
        self.db.execute("UPDATE events SET first=?", (1.5,))
        with self.assertRaises(ValueError):
            fingerprint(self.db, "synthetic")
        self.db.execute("UPDATE events SET first=?", ("x" * 1_300_000,))
        original_limit = self.db.getlimit(sqlite3.SQLITE_LIMIT_LENGTH)
        with self.assertRaises(sqlite3.DataError):
            fingerprint(self.db, "synthetic")
        self.assertEqual(self.db.getlimit(sqlite3.SQLITE_LIMIT_LENGTH), original_limit)
