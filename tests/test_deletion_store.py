"""Actual synthetic Windows journal storage, including interrupted checkpoint writes."""

import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from personalcontext.ingest.deletion.store import (
    append_identity,
    initialize_store,
    load_store,
)


@unittest.skipUnless(sys.platform == "win32", "Windows DPAPI and filesystem ACLs are required")
class DeletionStoreTests(unittest.TestCase):
    def test_append_and_reopen_without_reinitialization(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            initial, checkpoint = load_store(root)
            self.assertEqual(initial, ())
            event, source = str(uuid.uuid4()), str(uuid.uuid4())
            updated = append_identity(root, event, source, "synthetic-key")
            markers, reloaded = load_store(root)
            self.assertEqual(len(markers), 1)
            self.assertEqual(reloaded, updated)
            self.assertEqual(reloaded.count, checkpoint.count + 1)
            for path in root.iterdir():
                if path.is_file():
                    value = path.read_bytes()
                    for secret in (event.encode(), source.encode(), b"synthetic-key"):
                        self.assertNotIn(secret, value)
            with self.assertRaises(ValueError):
                initialize_store(root)

    def test_interrupted_checkpoint_recovers_and_missing_files_fail_closed(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            with patch("personalcontext.ingest.deletion.store.replace_anchor", side_effect=OSError("synthetic")), \
                    self.assertRaises(ValueError):
                append_identity(root, str(uuid.uuid4()), str(uuid.uuid4()), "synthetic-key")
            markers, checkpoint = load_store(root)
            self.assertEqual((len(markers), checkpoint.count), (1, 1))
            (root / "key.dpapi").unlink()
            with self.assertRaises(ValueError):
                load_store(root)
            (root / "journal.bin").unlink()
            (root / "checkpoint.dpapi").unlink()
            with self.assertRaises(ValueError):
                initialize_store(root)

    def test_partial_initialization_is_not_silently_recreated(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            from personalcontext.ingest.deletion.store import write_new

            def fail_second(path, name, value):
                if name == "journal.bin":
                    raise OSError("synthetic")
                return write_new(path, name, value)

            with patch("personalcontext.ingest.deletion.store.write_new", side_effect=fail_second), \
                    self.assertRaises(ValueError):
                initialize_store(root)
            self.assertTrue((root / "key.dpapi").exists())
            with self.assertRaises(ValueError):
                initialize_store(root)
            with self.assertRaises(ValueError):
                load_store(root)

    def test_corruption_and_hardlinked_journal_fail_closed(self):
        from test_tls_file_acl import protect_fixture

        for name in (".initialized", "checkpoint.dpapi", "key.dpapi", "journal.bin"):
            with self.subTest(file=name), tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
                parent, root = Path(directory), Path(directory) / "journal"
                root.mkdir()
                protect_fixture(parent, root)
                initialize_store(root)
                path = root / name
                data = bytearray(path.read_bytes())
                data[-1] ^= 1
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    load_store(root)
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            os.link(root / "journal.bin", parent / "synthetic-hardlink")
            with self.assertRaises(ValueError):
                append_identity(root, str(uuid.uuid4()), str(uuid.uuid4()), "synthetic-key")

