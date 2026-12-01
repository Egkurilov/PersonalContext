"""Empty-journal validation must reject the same damaged outbox as the join."""

import random
import sqlite3
import unittest

from personalcontext.ingest.deletion.empty_ledger import validate_empty_ledger
from personalcontext.ingest.deletion.marker import _identity_macs
from personalcontext.ingest.deletion.reconcile import _unsupported_work

KEY = b"x" * 32
EVENTS = ("11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222")
SOURCE = "33333333-3333-4333-8333-333333333333"


def reference(connection):
    if _unsupported_work(connection):
        raise ValueError("unsupported")
    rows = connection.execute("SELECT e.event_id,e.source_id,e.source_event_key,e.job_key,j.kind,j.status "
                              "FROM events e LEFT JOIN jobs j ON j.idempotency_key=e.job_key")
    for event_id, source_id, source_key, job_key, kind, status in rows:
        if (not isinstance(event_id, str) or job_key != "event:" + event_id or kind != "event.normalize.v1"
                or status not in ("pending", "running", "done", "failed")):
            raise ValueError("invalid")
        _identity_macs(KEY, event_id, source_id, source_key)


class EmptyLedgerEquivalenceTests(unittest.TestCase):
    def test_nonbinary_job_collations_cannot_hide_invalid_values(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.executescript("CREATE TABLE events(event_id TEXT,source_id TEXT,source_event_key TEXT,job_key TEXT);"
                                 "CREATE TABLE jobs(idempotency_key TEXT,kind TEXT COLLATE NOCASE,status TEXT COLLATE NOCASE);")
        key = "event:" + EVENTS[0]
        connection.execute("INSERT INTO events VALUES (?,?,?,?)", (EVENTS[0], SOURCE, "safe", key))
        for kind, status in (("EVENT.NORMALIZE.V1", "pending"), ("event.normalize.v1", "PENDING")):
            connection.execute("DELETE FROM jobs")
            connection.execute("INSERT INTO jobs VALUES (?,?,?)", (key, kind, status))
            with self.assertRaises(ValueError):
                reference(connection)
            with self.assertRaises(ValueError):
                validate_empty_ledger(connection, KEY)

    def test_valid_and_specific_invalid_outboxes(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.executescript("CREATE TABLE events(event_id TEXT,source_id TEXT,source_event_key TEXT,job_key TEXT);"
                                 "CREATE TABLE jobs(idempotency_key TEXT,kind TEXT,status TEXT);")
        key = "event:" + EVENTS[0]
        connection.execute("INSERT INTO events VALUES (?,?,?,?)", (EVENTS[0], SOURCE, "safe", key))
        connection.execute("INSERT INTO jobs VALUES (?,?,?)", (key, "event.normalize.v1", "pending"))
        for status in ("pending", "running", "done", "failed"):
            connection.execute("UPDATE jobs SET status=?", (status,))
            self.assertIsNone(validate_empty_ledger(connection, KEY))
        connection.execute("UPDATE jobs SET status='pending'")
        for statement, restore in (("DELETE FROM jobs", "INSERT INTO jobs VALUES (?, 'event.normalize.v1', 'pending')"),
                                   ("UPDATE jobs SET status='bad'", "UPDATE jobs SET status='pending'"),
                                   ("UPDATE events SET source_event_key='bad/key'", "UPDATE events SET source_event_key='safe'")):
            connection.execute(statement)
            with self.assertRaises(ValueError):
                validate_empty_ledger(connection, KEY)
            connection.execute(restore, (key,) if "?" in restore else ())

    def test_synthetic_rows_and_corruption_match_join(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.executescript("CREATE TABLE events(event_id TEXT,source_id TEXT,source_event_key TEXT,job_key TEXT);"
                                 "CREATE TABLE jobs(idempotency_key TEXT,kind TEXT,status TEXT);")
        rng = random.Random(7403)
        keys = ["event:" + event for event in EVENTS] + [None, "other", b"event:binary"]
        for _ in range(1200):
            connection.execute("DELETE FROM events")
            connection.execute("DELETE FROM jobs")
            for event in EVENTS[:rng.randrange(3)]:
                source = rng.choice([SOURCE, SOURCE, "bad", None])
                source_key = rng.choice(["safe", "safe", "bad/key", None])
                job_key = rng.choice(["event:" + event, "event:" + event, *keys])
                connection.execute("INSERT INTO events VALUES (?,?,?,?)", (event, source, source_key, job_key))
            for job_key in rng.sample(keys, rng.randrange(len(keys) + 1)):
                kind = rng.choice(["event.normalize.v1", "event.normalize.v1", None, "other"])
                status = rng.choice(["pending", "running", "done", "failed", "bad", None])
                connection.execute("INSERT INTO jobs VALUES (?,?,?)", (job_key, kind, status))
            with self.subTest(case=_):
                try:
                    reference(connection)
                except (ValueError, TypeError, UnicodeError):
                    with self.assertRaises((ValueError, TypeError, UnicodeError)):
                        if _unsupported_work(connection):
                            raise ValueError("unsupported")
                        validate_empty_ledger(connection, KEY)
                else:
                    self.assertFalse(_unsupported_work(connection))
                    self.assertIsNone(validate_empty_ledger(connection, KEY))
