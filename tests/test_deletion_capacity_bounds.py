"""Synthetic rowid bounds never underreserve protected deletion markers."""

import random
import sqlite3
import unittest
from unittest.mock import patch

from personalcontext.ingest.deletion.capacity import available_slots
from personalcontext.ingest.deletion.checkpoint import Checkpoint


class CapacityBoundsTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE alembic_version(version_num TEXT)")
        self.db.execute("INSERT INTO alembic_version VALUES ('0021')")
        self.db.execute("CREATE TABLE events(value TEXT)")
        self.db.execute("CREATE TABLE contents(value TEXT)")
        self.db.commit()
        self.checkpoint = Checkpoint(b"a" * 16, 2, b"b" * 32, b"c" * 32)
        self.guard = patch("personalcontext.ingest.deletion.capacity.supported_tables", return_value=True)
        self.guard.start()
        self.addCleanup(self.guard.stop)
        self.addCleanup(self.db.close)

    def begin(self):
        self.db.commit()
        self.db.execute("BEGIN IMMEDIATE")

    def test_dense_and_gapped_negative_rowids_prove_batch_capacity(self):
        self.db.executemany("INSERT INTO events(rowid,value) VALUES (?,?)", [(-2, "a"), (0, "b"), (3, "c")])
        self.db.executemany("INSERT INTO contents(rowid,value) VALUES (?,?)", [(5, "a"), (6, "b")])
        self.begin()
        queries = []
        self.db.set_trace_callback(queries.append)
        with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 20):
            self.assertEqual(available_slots(self.db, self.checkpoint, required=3), 3)
            self.assertFalse(any("count(*)" in query.lower() for query in queries))
            self.assertEqual(available_slots(self.db, self.checkpoint), 13)

    def test_sparse_rowids_fall_back_to_exact_count(self):
        self.db.executemany("INSERT INTO events(rowid,value) VALUES (?,?)", [(1, "a"), (1_000_000, "b")])
        self.begin()
        queries = []
        self.db.set_trace_callback(queries.append)
        with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 10):
            self.assertEqual(available_slots(self.db, self.checkpoint, required=3), 6)
        self.assertTrue(any("count(*)" in query.lower() for query in queries))

    def test_extreme_integer_rowids_fall_back_without_overflow(self):
        self.db.executemany("INSERT INTO events(rowid,value) VALUES (?,?)",
                            [(-(2**63), "a"), (2**63 - 1, "b")])
        self.begin()
        with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 10):
            self.assertEqual(available_slots(self.db, self.checkpoint, required=3), 6)

    def test_unavailable_table_list_pragma_uses_exact_counts(self):
        db = self.db
        self.begin()

        class LegacyMetadata:
            in_transaction = True

            def execute(self, query, parameters=()):
                if query == "PRAGMA main.table_list":
                    return db.execute("SELECT 1 WHERE 0")
                return db.execute(query, parameters)

        with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 10):
            self.assertEqual(available_slots(LegacyMetadata(), self.checkpoint, required=3), 8)

    def test_shadowed_rowid_and_without_rowid_use_exact_count(self):
        for definition in ("CREATE TABLE events(rowid TEXT, value TEXT)",
                           "CREATE TABLE events(value TEXT PRIMARY KEY) WITHOUT ROWID"):
            with self.subTest(definition=definition):
                self.db.rollback()
                self.db.execute("DROP TABLE events")
                self.db.execute(definition)
                self.db.execute("INSERT INTO events(value) VALUES ('synthetic')")
                self.begin()
                queries = []
                self.db.set_trace_callback(queries.append)
                with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 20):
                    self.assertEqual(available_slots(self.db, self.checkpoint, required=3), 17)
                self.assertTrue(any("count(*)" in query.lower() for query in queries))
                self.db.set_trace_callback(None)

    def test_invalid_request_and_transaction_are_rejected(self):
        self.db.commit()
        with self.assertRaises(ValueError):
            available_slots(self.db, self.checkpoint, required=1)
        self.begin()
        for invalid in (-1, 101, True, 1.5):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                available_slots(self.db, self.checkpoint, required=invalid)

    def test_temporary_shadow_falls_back_to_counting_the_resolved_table(self):
        self.db.execute("CREATE TEMP TABLE EVENTS(value TEXT)")
        self.db.executemany("INSERT INTO temp.EVENTS VALUES (?)", [("synthetic",)] * 4)
        self.begin()
        with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 20):
            self.assertEqual(available_slots(self.db, self.checkpoint, required=3), 14)

    def test_synthetic_rowid_ranges_never_exceed_actual_capacity(self):
        rng = random.Random(7412)
        for _ in range(60):
            self.db.rollback()
            self.db.execute("DELETE FROM events")
            self.db.execute("DELETE FROM contents")
            for table in ("events", "contents"):
                rowids = rng.sample(range(-100, 101), rng.randrange(0, 12))
                self.db.executemany(f"INSERT INTO {table}(rowid,value) VALUES (?,?)", [(value, "s") for value in rowids])
            self.begin()
            with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 30):
                exact = available_slots(self.db, self.checkpoint)
                result = available_slots(self.db, self.checkpoint, required=5)
            self.assertLessEqual(result, exact)
            if result < 5:
                self.assertEqual(result, exact)
