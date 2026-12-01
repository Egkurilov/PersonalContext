"""A killed synthetic restore cannot strand a journal lock or partial target."""

import queue
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from contextlib import closing

import test_restore_publication_race as fixture

from personalcontext.storage.restore import restore_backup


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RestorePublicationCrashTests(unittest.TestCase):
    setUp = fixture.RestorePublicationRaceTests.setUp
    mark = fixture.RestorePublicationRaceTests.mark

    def test_killed_writer_releases_guard_and_does_not_publish_partial_file(self):
        destination = self.parent / "interrupted.db"
        code = """
import sys
from pathlib import Path
from unittest.mock import patch
import win32file
from personalcontext.storage.restore import restore_backup
write = win32file.WriteFile
def pause(*args):
    result = write(*args)
    print('writing', flush=True)
    sys.stdin.readline()
    return result
with patch('win32file.WriteFile', side_effect=pause):
    restore_backup(Path(sys.argv[1]), Path(sys.argv[2]))
"""
        process = subprocess.Popen([sys.executable, "-c", code, str(self.backup), str(destination)],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, creationflags=subprocess.CREATE_NO_WINDOW)
        lines = queue.Queue(maxsize=1)
        reader = threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True)
        reader.start()
        try:
            self.assertEqual(lines.get(timeout=20).strip(), "writing")
            self.assertFalse(destination.exists())
            with self.assertRaises(ValueError):
                self.mark()
            process.kill()
            process.wait(timeout=10)
            self.assertNotEqual(process.returncode, 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
            reader.join(timeout=5)
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
        self.assertFalse(destination.exists())
        deadline = time.monotonic() + 5
        while list(self.parent.glob(".restore-*.tmp")) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(list(self.parent.glob(".restore-*.tmp")), [])
        self.assertEqual(self.mark().count, 1)
        restore_backup(self.backup, destination)
        with closing(sqlite3.connect(destination)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 0)
