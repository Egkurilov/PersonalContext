"""A second flushed batch marker survives process exit before its checkpoint."""

import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

from personalcontext.ingest.deletion.store import initialize_store, load_store

_CHILD = r"""
import os, sys
from pathlib import Path
from unittest.mock import patch
from personalcontext.ingest.deletion import store
from personalcontext.ingest.deletion.store_guard import protected_store
root, source = Path(sys.argv[1]), sys.argv[2]
original, calls = store.replace_anchor, [0]
def crash_on_second(*args):
    calls[0] += 1
    if calls[0] == 2:
        os._exit(23)
    return original(*args)
with protected_store(root):
    protected, _, _, checkpoint = store._load_locked(root)
    with patch.object(store, 'replace_anchor', side_effect=crash_on_second):
        for i, event in enumerate(sys.argv[3:]):
            checkpoint = store._append_verified_locked(root, protected, checkpoint, event, source, f'synthetic-{i}')
"""


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class BatchAppendCrashTests(unittest.TestCase):
    def test_second_flushed_marker_recovers_after_process_exit(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            child = subprocess.run([sys.executable, "-c", _CHILD, str(root), str(uuid.uuid4()),
                                    str(uuid.uuid4()), str(uuid.uuid4())], capture_output=True, timeout=15, check=False)
            self.assertEqual(child.returncode, 23)
            markers, checkpoint = load_store(root)
            self.assertEqual((len(markers), checkpoint.count), (2, 2))
            self.assertEqual(load_store(root), (markers, checkpoint))
