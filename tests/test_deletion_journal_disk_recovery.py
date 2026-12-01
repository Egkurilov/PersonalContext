"""Recover a synthetic flushed suffix after a child exits before checkpoint publication."""

import os
import secrets
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

from personalcontext.ingest.deletion.chain import append_marker, new_chain
from personalcontext.ingest.deletion.marker import deletion_marker
from personalcontext.ingest.deletion.recovery import recover_extension

_WRITER = """
import os, sys
with open(sys.argv[1], 'ab') as output:
    output.write(sys.stdin.buffer.read())
    output.flush()
    os.fsync(output.fileno())
os._exit(23)
"""


class DeletionJournalDiskRecoveryTests(unittest.TestCase):
    def test_flushed_suffix_survives_process_exit_before_checkpoint(self):
        key, source = secrets.token_bytes(32), str(uuid.uuid4())
        marker = deletion_marker(key, str(uuid.uuid4()), source, "synthetic-key")
        empty, checkpoint = new_chain(key)
        complete, latest = append_marker(key, empty, checkpoint, marker)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic-journal"
            path.write_bytes(empty)
            process = subprocess.run([sys.executable, "-c", _WRITER, str(path)], input=complete[len(empty):],
                                     capture_output=True, timeout=10, check=False)
            self.assertEqual(process.returncode, 23)
            self.assertEqual(recover_extension(key, path.read_bytes(), checkpoint), ((marker,), latest))
            with path.open("r+b") as output:
                output.truncate(len(complete) - 1)
                output.flush()
                os.fsync(output.fileno())
            with self.assertRaises(ValueError):
                recover_extension(key, path.read_bytes(), checkpoint)
