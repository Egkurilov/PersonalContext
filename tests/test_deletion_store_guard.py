"""Windows deletion storage must hold a private root and an exclusive lock."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from personalcontext.ingest.deletion.store_guard import protected_store


@unittest.skipUnless(sys.platform == "win32", "Windows ACL and file handles are required")
class DeletionStoreGuardTests(unittest.TestCase):
    def test_private_root_and_exclusive_lock(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            with protected_store(root), self.assertRaises(ValueError), protected_store(root):
                self.fail("A second store lock was accepted")
            with protected_store(root):
                self.assertTrue((root / ".lock").is_file())

    def test_world_writable_root_and_reparse_lock_are_rejected(self):
        import win32con
        import win32security
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            descriptor = win32security.GetNamedSecurityInfo(str(root), win32security.SE_FILE_OBJECT,
                                                            win32security.DACL_SECURITY_INFORMATION)
            acl = descriptor.GetSecurityDescriptorDacl()
            everyone = win32security.CreateWellKnownSid(win32security.WinWorldSid, None)
            acl.AddAccessAllowedAce(win32security.ACL_REVISION, win32con.GENERIC_ALL, everyone)
            win32security.SetNamedSecurityInfo(str(root), win32security.SE_FILE_OBJECT,
                                               win32security.DACL_SECURITY_INFORMATION, None, None, acl, None)
            with self.assertRaises(ValueError), protected_store(root):
                self.fail("Untrusted directory ACL was accepted")
            protect_fixture(root)
            target = parent / "synthetic-target"
            target.write_bytes(b"synthetic")
            try:
                os.symlink(target, root / ".lock")
            except OSError as error:
                self.skipTest(f"Synthetic symlink unavailable: {error.winerror}")
            with self.assertRaises(ValueError), protected_store(root):
                self.fail("Reparse lock was accepted")
            self.assertEqual(target.read_bytes(), b"synthetic")
