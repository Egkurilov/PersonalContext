"""Synthetic exhausted leases must not unnecessarily delay ready jobs."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from personalcontext.jobs import repository
from personalcontext.storage.initialize import initialize_database


class ClaimBacklogTests(unittest.TestCase):
    def test_lease_starts_when_the_candidate_is_claimed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "jobs.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                repository.enqueue(connection, "fixture", "ready")
                connection.commit()
                with patch.object(repository.time, "time", side_effect=[100, 200]):
                    job = repository.claim(connection, ("fixture",), 60)
                connection.commit()
                self.assertEqual(job[0], "ready")
                self.assertEqual(connection.execute("SELECT lease_until FROM jobs").fetchone(), (260,))
                with patch.object(repository.time, "time", return_value=201):
                    repository.finish(connection, "ready", job[3], 1, True)
                connection.commit()
                self.assertEqual(connection.execute("SELECT status FROM jobs").fetchone(), ("done",))

    def test_clock_rollback_during_claim_fails_without_leasing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "jobs.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                repository.enqueue(connection, "fixture", "ready")
                connection.commit()
                with (patch.object(repository.time, "time", side_effect=[100, 99]),
                      self.assertRaisesRegex(RuntimeError, "clock unavailable")):
                    repository.claim(connection, ("fixture",), 60)
                connection.rollback()
                self.assertEqual(connection.execute("SELECT status,attempts,lease_until FROM jobs").fetchone(),
                                 ("pending", 0, None))

    def test_due_exhausted_jobs_are_failed_before_claiming_next(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "jobs.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection, patch.object(repository.time, "time", return_value=100):
                for key in ("a", "b", "c", "active", "future", "other"):
                    repository.enqueue(connection, "other" if key == "other" else "fixture", key)
                    connection.commit()
                connection.execute("UPDATE jobs SET status='running',attempts=5,lease_until=90,lease_token='old' WHERE idempotency_key IN ('a','b','other')")
                connection.execute("UPDATE jobs SET status='running',attempts=5,lease_until=110,lease_token='live' WHERE idempotency_key='active'")
                connection.execute("UPDATE jobs SET attempts=5,retry_at=110 WHERE idempotency_key='future'")
                connection.commit()
                job = repository.claim(connection, ("fixture",), 60)
                connection.commit()
                self.assertEqual((job[0], job[2]), ("c", 1))
                rows = dict(connection.execute("SELECT idempotency_key,status FROM jobs"))
                self.assertEqual(rows, {"a": "failed", "b": "failed", "c": "running", "active": "running",
                                        "future": "pending", "other": "running"})
                self.assertEqual(connection.execute("SELECT lease_token FROM jobs WHERE idempotency_key='active'").fetchone(), ("live",))

    def test_exhausted_backlog_has_bounded_transaction(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "jobs.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection, patch.object(repository.time, "time", return_value=100):
                connection.executemany("INSERT INTO jobs(idempotency_key,kind,status,attempts,retry_at) VALUES (?, 'fixture','pending',5,0)",
                                       [(f"{index:03}",) for index in range(33)])
                connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES ('ready','fixture','pending')")
                connection.commit()
                self.assertIsNone(repository.claim(connection, ("fixture",), 60))
                connection.commit()
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs WHERE status='failed'").fetchone(), (32,))
                job = repository.claim(connection, ("fixture",), 60)
                connection.commit()
                self.assertEqual((job[0], job[2]), ("ready", 1))

    def test_failed_claim_rolls_back_prior_exhaustion_updates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "jobs.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection, patch.object(repository.time, "time", return_value=100):
                connection.executemany("INSERT INTO jobs(idempotency_key,kind,status,attempts) VALUES (?, 'fixture','pending',5)",
                                       [("a",), ("b",)])
                connection.execute("CREATE TRIGGER reject_b BEFORE UPDATE ON jobs WHEN old.idempotency_key='b' "
                                   "BEGIN SELECT RAISE(ABORT, 'synthetic'); END")
                connection.commit()
                with self.assertRaises(sqlite3.IntegrityError):
                    repository.claim(connection, ("fixture",), 60)
                connection.rollback()
                self.assertEqual(connection.execute("SELECT idempotency_key,status FROM jobs ORDER BY idempotency_key").fetchall(),
                                 [("a", "pending"), ("b", "pending")])

    def test_mutated_candidate_is_never_claimed_from_stale_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "jobs.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection, patch.object(repository.time, "time", return_value=100):
                connection.execute("INSERT INTO jobs(idempotency_key,kind,status,attempts) VALUES ('a','fixture','pending',5)")
                connection.execute("INSERT INTO jobs(idempotency_key,kind,status,attempts) VALUES ('b','fixture','pending',0)")
                connection.execute("CREATE TRIGGER mutate_b AFTER UPDATE ON jobs WHEN old.idempotency_key='a' "
                                   "BEGIN UPDATE jobs SET status='done' WHERE idempotency_key='b'; END")
                connection.commit()
                with self.assertRaises(RuntimeError):
                    repository.claim(connection, ("fixture",), 60)
                connection.rollback()
                self.assertEqual(connection.execute("SELECT idempotency_key,status FROM jobs ORDER BY idempotency_key").fetchall(),
                                 [("a", "pending"), ("b", "pending")])
