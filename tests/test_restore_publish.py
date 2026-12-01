"""A restore publishes only complete snapshots and never replaces a file."""

import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from personalcontext.storage.restore_publish import publish_snapshot


@unittest.skipUnless(sys.platform == "win32", "Windows ACL and NTFS semantics are required")
class RestorePublishTests(unittest.TestCase):
    def test_existing_target_is_never_replaced_and_temporary_files_are_removed(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent = Path(directory)
            protect_fixture(parent)
            target = parent / "restored.db"
            target.write_bytes(b"synthetic-existing")
            with self.assertRaises(FileExistsError):
                publish_snapshot(target, b"synthetic-new")
            self.assertEqual(target.read_bytes(), b"synthetic-existing")
            self.assertEqual({p.name for p in parent.iterdir()}, {"restored.db"})

    def test_concurrent_publish_has_one_complete_winner(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent = Path(directory)
            protect_fixture(parent)
            target = parent / "restored.db"
            values = (b"synthetic-one" * 100, b"synthetic-two" * 100)
            def run(value):
                try:
                    publish_snapshot(target, value)
                    return "ok"
                except FileExistsError:
                    return "exists"
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(run, values))
            self.assertCountEqual(results, ["ok", "exists"])
            self.assertIn(target.read_bytes(), values)
            self.assertEqual({p.name for p in parent.iterdir()}, {"restored.db"})

    def test_untrusted_directory_is_rejected_without_a_file(self):
        import win32con
        import win32security
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent = Path(directory)
            protect_fixture(parent)
            descriptor = win32security.GetNamedSecurityInfo(str(parent), win32security.SE_FILE_OBJECT,
                                                            win32security.DACL_SECURITY_INFORMATION)
            acl = descriptor.GetSecurityDescriptorDacl()
            acl.AddAccessAllowedAce(win32security.ACL_REVISION, win32con.GENERIC_READ,
                                    win32security.CreateWellKnownSid(win32security.WinWorldSid, None))
            win32security.SetNamedSecurityInfo(str(parent), win32security.SE_FILE_OBJECT,
                                               win32security.DACL_SECURITY_INFORMATION, None, None, acl, None)
            try:
                with self.assertRaises(ValueError):
                    publish_snapshot(parent / "restored.db", b"synthetic-snapshot")
                self.assertEqual(list(parent.iterdir()), [])
            finally:
                protect_fixture(parent)

    def test_process_killed_before_publish_leaves_no_final_file(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent = Path(directory)
            protect_fixture(parent)
            target = parent / "restored.db"
            script = ("import os,sys; from pathlib import Path; "
                      "import personalcontext.storage.restore_publish as p; "
                      "p.os.link=lambda *a,**k: os._exit(42); "
                      "p.publish_snapshot(Path(sys.argv[1]), b'synthetic-snapshot')")
            result = subprocess.run([sys.executable, "-c", script, str(target)], capture_output=True, timeout=15, check=False)
            self.assertEqual(result.returncode, 42, result.stderr.decode(errors="replace"))
            self.assertFalse(target.exists())
            self.assertEqual(list(parent.glob(".restore-*.tmp")), [])

    def test_process_killed_before_fsync_leaves_no_final_file(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent = Path(directory)
            protect_fixture(parent)
            target = parent / "restored.db"
            script = ("import os,sys; from pathlib import Path; "
                      "import personalcontext.storage.restore_publish as p; "
                      "import win32file; win32file.FlushFileBuffers=lambda *a,**k: os._exit(44); "
                      "p.publish_snapshot(Path(sys.argv[1]), b'synthetic-snapshot')")
            result = subprocess.run([sys.executable, "-c", script, str(target)], capture_output=True, timeout=15, check=False)
            self.assertEqual(result.returncode, 44, result.stderr.decode(errors="replace"))
            self.assertFalse(target.exists())
            self.assertEqual(list(parent.glob(".restore-*.tmp")), [])

    def test_process_killed_after_publish_keeps_complete_file(self):
        from test_tls_file_acl import protect_fixture

        from personalcontext.network.tls_file_acl import locked_tls_material

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent = Path(directory)
            protect_fixture(parent)
            target = parent / "restored.db"
            script = ("import os,sys; from pathlib import Path; "
                      "import personalcontext.storage.restore_publish as p; real=p.os.link; "
                      "p.os.link=lambda *a,**k: (real(*a,**k),os._exit(43)); "
                      "p.publish_snapshot(Path(sys.argv[1]), b'synthetic-snapshot')")
            result = subprocess.run([sys.executable, "-c", script, str(target)], capture_output=True, timeout=15, check=False)
            self.assertEqual(result.returncode, 43, result.stderr.decode(errors="replace"))
            with locked_tls_material(parent, target, target):
                self.assertEqual(target.read_bytes(), b"synthetic-snapshot")
            self.assertEqual(list(parent.glob(".restore-*.tmp")), [])
