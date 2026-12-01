"""Windows restore temporary handles clean up on I/O failure."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.storage.restore_publish import publish_snapshot


@unittest.skipUnless(sys.platform == "win32", "Windows ACL and NTFS semantics are required")
class RestorePublishFailureTests(unittest.TestCase):
    def test_write_flush_and_link_failure_remove_only_temporary_file(self):
        from test_tls_file_acl import protect_fixture

        cases = (("win32file.WriteFile", (0, 0)), ("win32file.FlushFileBuffers", OSError("synthetic failure")),
                 ("personalcontext.storage.restore_publish.os.link", OSError("synthetic failure")))
        for name, outcome in cases:
            with self.subTest(name=name), tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
                parent = Path(directory)
                protect_fixture(parent)
                sentinel = parent / "unrelated"
                sentinel.write_bytes(b"synthetic-unrelated")
                target = parent / "restored.db"
                arguments = {"side_effect": outcome} if isinstance(outcome, Exception) else {"return_value": outcome}
                with patch(name, **arguments), self.assertRaises(OSError):
                    publish_snapshot(target, b"synthetic-snapshot")
                self.assertFalse(target.exists())
                self.assertEqual(sentinel.read_bytes(), b"synthetic-unrelated")
                self.assertEqual({p.name for p in parent.iterdir()}, {"unrelated"})

    def test_large_snapshot_is_written_in_multiple_chunks(self):
        import win32file
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent = Path(directory)
            protect_fixture(parent)
            target = parent / "restored.db"
            content = b"synthetic" * 140_000
            with patch("win32file.WriteFile", wraps=win32file.WriteFile) as writer:
                publish_snapshot(target, content)
                self.assertGreater(writer.call_count, 1)
            self.assertEqual(target.read_bytes(), content)
            self.assertEqual({p.name for p in parent.iterdir()}, {"restored.db"})

    def test_partial_writes_are_retried_without_losing_bytes(self):
        import win32file
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent = Path(directory)
            protect_fixture(parent)
            target, content = parent / "restored.db", b"synthetic-partial-write"
            original = win32file.WriteFile
            with patch("win32file.WriteFile", side_effect=lambda handle, chunk: original(handle, chunk[:3])) as writer:
                publish_snapshot(target, content)
                self.assertGreater(writer.call_count, 1)
            self.assertEqual(target.read_bytes(), content)
