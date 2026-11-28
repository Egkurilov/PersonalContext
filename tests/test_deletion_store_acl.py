"""A journal file writable by another principal is not trusted."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from personalcontext.ingest.deletion.store import initialize_store, load_store


@unittest.skipUnless(sys.platform == "win32", "Windows ACLs are required")
class DeletionStoreAclTests(unittest.TestCase):
    def test_untrusted_file_acl_fails_closed(self):
        import win32con
        import win32security
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            path = root / "journal.bin"
            descriptor = win32security.GetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT,
                                                            win32security.DACL_SECURITY_INFORMATION)
            acl = descriptor.GetSecurityDescriptorDacl()
            everyone = win32security.CreateWellKnownSid(win32security.WinWorldSid, None)
            acl.AddAccessAllowedAce(win32security.ACL_REVISION, win32con.GENERIC_WRITE, everyone)
            win32security.SetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT,
                                               win32security.DACL_SECURITY_INFORMATION, None, None, acl, None)
            with self.assertRaises(ValueError):
                load_store(root)
