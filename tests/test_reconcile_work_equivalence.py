"""The indexed orphan check must retain the original SQLite semantics."""

import itertools
import sqlite3
import unittest

from personalcontext.ingest.deletion.reconcile import _unsupported_work


class ReconcileWorkEquivalenceTests(unittest.TestCase):
    def test_synthetic_sqlite_values_match_original_check(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.executescript("CREATE TABLE jobs(idempotency_key TEXT, kind TEXT);"
                                 "CREATE TABLE events(job_key TEXT);")
        original = ("SELECT 1 FROM jobs j LEFT JOIN events e ON e.job_key=j.idempotency_key "
                    "WHERE j.kind!='event.normalize.v1' OR e.job_key IS NULL LIMIT 1")
        values = (None, "", "event:alpha", "EVENT:ALPHA", "0", 0, b"event:alpha")
        kinds = (None, "event.normalize.v1", "other")
        for job_key, event_key, kind in itertools.product(values, values, kinds):
            connection.execute("DELETE FROM jobs")
            connection.execute("DELETE FROM events")
            connection.execute("INSERT INTO jobs VALUES (?, ?)", (job_key, kind))
            connection.execute("INSERT INTO events VALUES (?)", (event_key,))
            expected = connection.execute(original).fetchone() is not None
            with self.subTest(job_key=job_key, event_key=event_key, kind=kind):
                self.assertEqual(_unsupported_work(connection), expected)

    def test_empty_and_mixed_jobs(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.executescript("CREATE TABLE jobs(idempotency_key TEXT, kind TEXT);"
                                 "CREATE TABLE events(job_key TEXT);")
        self.assertFalse(_unsupported_work(connection))
        connection.executemany("INSERT INTO jobs VALUES (?, ?)",
                               [("a", "event.normalize.v1"), ("b", "event.normalize.v1")])
        connection.execute("INSERT INTO events VALUES ('a')")
        self.assertTrue(_unsupported_work(connection))
        connection.execute("INSERT INTO events VALUES ('b')")
        self.assertFalse(_unsupported_work(connection))
        connection.execute("UPDATE jobs SET kind='other' WHERE idempotency_key='b'")
        self.assertTrue(_unsupported_work(connection))

    def test_job_column_collation_does_not_hide_unmatched_keys(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.executescript("CREATE TABLE jobs(idempotency_key TEXT COLLATE NOCASE, kind TEXT);"
                                 "CREATE TABLE events(job_key TEXT COLLATE BINARY);"
                                 "INSERT INTO jobs VALUES ('EVENT:ALPHA', 'event.normalize.v1');"
                                 "INSERT INTO events VALUES ('event:alpha');")
        self.assertTrue(_unsupported_work(connection))
