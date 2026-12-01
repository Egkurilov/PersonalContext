"""Synthetic records cannot expire unnoticed while restore writes its temporary file."""

import hashlib
import sqlite3
import sys
import unittest
from contextlib import closing
from unittest.mock import patch

import test_restore_publication_race as fixture

from personalcontext.storage.backup import backup_database
from personalcontext.storage.restore import restore_backup


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RestoreExpiryPublicationTests(unittest.TestCase):
    setUp = fixture.RestorePublicationRaceTests.setUp
    mark = fixture.RestorePublicationRaceTests.mark

    def exercise_expiry(self, content):
        import win32file

        path = self.parent / "synthetic.db"
        expiry = 2000
        with closing(sqlite3.connect(path)) as db:
            if content:
                db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (self.event,))
                body = "Synthetic article"
                db.execute("INSERT INTO contents VALUES (?,?,?,?,?,?)", (self.event, body, hashlib.sha256(body.encode()).digest(),
                                                                          expiry - 10, expiry, 1))
            else:
                db.execute("UPDATE events SET expires_at=? WHERE event_id=?", (expiry, self.event))
            db.commit()
            backup = backup_database(db, path)
        destination = self.parent / "expired-during-write.db"
        original, calls, late = win32file.FlushFileBuffers, [], [False]
        def finish_after_expiry(handle):
            result = original(handle)
            calls.append(True)
            late[0] = True
            return result
        with (patch("win32file.FlushFileBuffers", side_effect=finish_after_expiry),
              patch("personalcontext.storage.restore_expiry._wall_time", side_effect=lambda: float(expiry if late[0] else expiry - 1)),
              patch("personalcontext.storage.restore_expiry._monotonic_time", side_effect=lambda: 11.0 if late[0] else 10.0),
              self.assertRaises(sqlite3.DatabaseError)):
            restore_backup(backup, destination)
        self.assertEqual(calls, [True])
        self.assertFalse(destination.exists())
        self.assertEqual(list(self.parent.glob(".restore-*.tmp")), [])
        self.assertEqual(self.mark().count, 1)

    def test_event_expiring_during_write_is_not_published(self):
        self.exercise_expiry(False)

    def test_content_expiring_during_write_is_not_published(self):
        self.exercise_expiry(True)

    def test_published_snapshot_is_writable_after_reopening(self):
        destination = self.parent / "valid.db"
        restore_backup(self.backup, destination)
        with closing(sqlite3.connect(destination)) as db:
            self.assertEqual(db.execute("PRAGMA query_only").fetchone(), (0,))
            db.execute("INSERT INTO app_metadata(key,value) VALUES ('synthetic-write','ok')")
            db.commit()
            self.assertEqual(db.execute("SELECT value FROM app_metadata WHERE key='synthetic-write'").fetchone(), ("ok",))
