"""Only isolated restore snapshots may retire synthetic job leases."""

import hashlib
import os
import sqlite3
import sys
import tempfile
import unittest
import uuid
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from personalcontext.ingest.deletion.store import (
    append_identity,
    initialize_store,
    load_store,
)
from personalcontext.jobs import repository
from personalcontext.storage.backup import backup_database
from personalcontext.storage.initialize import initialize_database
from personalcontext.storage.restore import restore_backup
from personalcontext.storage.snapshot_leases.retire import retire_snapshot_leases


class SnapshotLeaseValidationTests(unittest.TestCase):
    def test_rejects_attached_database(self):
        with closing(sqlite3.connect(":memory:")) as snapshot:
            snapshot.execute("ATTACH DATABASE ':memory:' AS other")
            with self.assertRaises(ValueError):
                retire_snapshot_leases(snapshot)

    def test_rejects_persistent_database_and_malformed_running_lease(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as source:
                with self.assertRaises(ValueError):
                    retire_snapshot_leases(source)
                source.execute("INSERT INTO jobs(idempotency_key,kind,status,attempts,lease_token,lease_until) "
                               "VALUES ('synthetic','event.normalize.v1','running',1,'bad',100)")
                source.commit()
                with closing(sqlite3.connect(":memory:")) as snapshot:
                    data = bytearray(source.serialize())
                    data[18:20] = b"\x01\x01"
                    snapshot.deserialize(bytes(data))
                    with self.assertRaises(ValueError):
                        retire_snapshot_leases(snapshot)
                    self.assertEqual(snapshot.execute("SELECT status FROM jobs").fetchone()[0], "running")


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RestoreSnapshotLeaseTests(unittest.TestCase):
    def test_marked_running_event_is_removed_and_other_lease_is_retired(self):
        from test_tls_file_acl import protect_fixture

        with (tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as temporary,
              patch.dict(os.environ, {"LOCALAPPDATA": temporary})):
            parent = Path(temporary)
            journal = parent / "PersonalContext" / "data" / "deletion"
            journal.mkdir(parents=True)
            protect_fixture(parent, journal.parent.parent, journal.parent, journal)
            initialize_store(journal)
            generation = load_store(journal)[1].generation.hex()
            path = parent / "source.db"
            initialize_database(path)
            device, source, marked, kept = (str(uuid.uuid4()) for _ in range(4))
            old_token = uuid.uuid4().hex
            with closing(sqlite3.connect(path)) as db:
                db.execute("INSERT INTO app_metadata(key,value) VALUES ('deletion:journal_generation',?)", (generation,))
                db.execute("INSERT INTO devices(device_id,token_hash,scope_mask,created_at) VALUES (?,?,1,1)", (device, b'x' * 32))
                db.execute("INSERT INTO sources VALUES (?,?,?,0,1,1,1)", (source, device, "browser"))
                for event, source_key in ((marked, "synthetic-first"), (kept, "synthetic-second")):
                    job = "event:" + event
                    db.execute("INSERT INTO jobs(idempotency_key,kind,status,attempts,lease_token,lease_until) "
                               "VALUES (?,'event.normalize.v1','running',1,?,?)", (job, old_token, 2**40))
                    db.execute("INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,kind,started_at,"
                               "observed_at,timezone,granularity,quality,policy_version,consent_scope,payload_json,"
                               "provenance_json,received_at,expires_at,job_key) VALUES (?,?,?,?,?,'web_visit',"
                               "'2026-01-01T00:00:00Z','2026-01-01T00:00:00Z','UTC','point','measured',"
                               "1,'metadata','{}','{}',1,?,?)", (event, device, source, source_key, b'a' * 32, 2**40, job))
                db.commit()
                backup = backup_database(db, path)
            before = hashlib.sha256(backup.read_bytes()).digest()
            append_identity(journal, marked, source, "synthetic-first")
            destination = parent / "restored.db"
            restore_backup(backup, destination)
            self.assertEqual(hashlib.sha256(backup.read_bytes()).digest(), before)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM jobs WHERE status='running'").fetchone()[0], 2)
            with closing(sqlite3.connect(destination)) as db:
                self.assertEqual(db.execute("SELECT event_id FROM events").fetchall(), [(kept,)])
                self.assertEqual(db.execute("SELECT status,attempts,lease_token,lease_until FROM jobs").fetchone(),
                                 ("pending", 1, None, None))
                repository.finish(db, "event:" + kept, old_token, 1, True)
                db.commit()
                self.assertEqual(db.execute("SELECT status FROM jobs").fetchone()[0], "pending")
                claimed = repository.claim(db, ("event.normalize.v1",), 60)
                db.commit()
                self.assertEqual(claimed[2], 2)
                self.assertNotEqual(claimed[3], old_token)
