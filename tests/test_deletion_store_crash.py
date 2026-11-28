"""Kill the actual synthetic store writer between journal flush and anchor replacement."""

import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

from personalcontext.ingest.deletion.store import initialize_store, load_store

_CHILD = """
import os, sys
from pathlib import Path
from unittest.mock import patch
from personalcontext.ingest.deletion.store import append_identity
with patch(sys.argv[4], side_effect=lambda *_: os._exit(23)):
    append_identity(Path(sys.argv[1]), sys.argv[2], sys.argv[3], 'synthetic-key')
"""


@unittest.skipUnless(sys.platform == "win32", "Windows DPAPI and filesystem ACLs are required")
class DeletionStoreCrashTests(unittest.TestCase):
    def test_process_exit_after_journal_flush_is_recovered(self):
        from test_tls_file_acl import protect_fixture

        boundaries = ("personalcontext.ingest.deletion.store.replace_anchor",
                      "personalcontext.ingest.deletion.store_files.os.replace")
        for boundary in boundaries:
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
                parent, root = Path(directory), Path(directory) / "journal"
                root.mkdir()
                protect_fixture(parent, root)
                initialize_store(root)
                child = subprocess.run([sys.executable, "-c", _CHILD, str(root), str(uuid.uuid4()), str(uuid.uuid4()),
                                        boundary], capture_output=True, timeout=15, check=False)
                self.assertEqual(child.returncode, 23)
                markers, checkpoint = load_store(root)
                self.assertEqual((len(markers), checkpoint.count), (1, 1))
                self.assertEqual(load_store(root), (markers, checkpoint))
