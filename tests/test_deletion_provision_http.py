"""Owner-triggered synthetic provisioning must never enable capture."""

import os
import secrets
import sys
import tempfile
import time
import unittest
from functools import partial
from pathlib import Path

from fastapi.testclient import TestClient

from personalcontext.app import create_app
from personalcontext.auth.bootstrap_store import issue_bootstrap

ORIGIN = "http://127.0.0.1:17890"


@unittest.skipUnless(sys.platform == "win32", "Windows DPAPI and ACLs are required")
class DeletionProvisionHttpTests(unittest.TestCase):
    def test_owner_only_provisioning_and_restart_remain_paused(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, data = Path(directory), Path(directory) / "data"
            data.mkdir()
            protect_fixture(parent, data)
            database, root = data / "context.db", data / "deletion"
            app = create_app(database, deletion_root=root)
            origin = {"Origin": ORIGIN}
            with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
                code = client.portal.call(app.state.scheduler.writer.submit, partial(issue_bootstrap, now=int(time.time())))
                password = secrets.token_urlsafe(24)
                client.post("/api/v1/auth/bootstrap", json={"code": code, "password": password}, headers=origin)
                csrf = client.post("/api/v1/auth/login", json={"password": password}, headers=origin).json()["csrf"]
                path = "/api/v1/privacy/deletion-journal"
                self.assertEqual(client.post(path, headers=origin).status_code, 403)
                self.assertEqual(client.post(path, headers={"X-CSRF-Token": csrf}).status_code, 403)
                self.assertFalse(root.exists())
                headers = {**origin, "X-CSRF-Token": csrf}
                self.assertEqual(client.post(path, headers=headers).status_code, 204)
                self.assertTrue(root.is_dir())
                self.assertTrue(app.state.capture_latch.is_paused())
                self.assertEqual(client.post(path, headers=headers).status_code, 409)
            with TestClient(create_app(database, deletion_root=root), base_url=ORIGIN,
                            client=("127.0.0.1", 1000)) as client:
                self.assertEqual(client.get("/readyz").status_code, 200)
                self.assertTrue(client.app.state.capture_latch.is_paused())

    def test_existing_empty_profile_does_not_get_a_new_journal(self):
        from test_tls_file_acl import protect_fixture

        from personalcontext.storage.initialize import initialize_database

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, data = Path(directory), Path(directory) / "data"
            data.mkdir()
            protect_fixture(parent, data)
            database, root = data / "context.db", data / "deletion"
            initialize_database(database)
            app = create_app(database, deletion_root=root)
            origin = {"Origin": ORIGIN}
            with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
                code = client.portal.call(app.state.scheduler.writer.submit, partial(issue_bootstrap, now=int(time.time())))
                password = secrets.token_urlsafe(24)
                client.post("/api/v1/auth/bootstrap", json={"code": code, "password": password}, headers=origin)
                csrf = client.post("/api/v1/auth/login", json={"password": password}, headers=origin).json()["csrf"]
                response = client.post("/api/v1/privacy/deletion-journal", headers={**origin, "X-CSRF-Token": csrf})
                self.assertEqual(response.status_code, 409)
                self.assertFalse(root.exists())

    def test_untrusted_parent_acl_does_not_create_journal(self):
        import win32con
        import win32security
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, data = Path(directory), Path(directory) / "data"
            data.mkdir()
            protect_fixture(parent, data)
            database, root = data / "context.db", data / "deletion"
            app = create_app(database, deletion_root=root)
            origin = {"Origin": ORIGIN}
            with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
                code = client.portal.call(app.state.scheduler.writer.submit, partial(issue_bootstrap, now=int(time.time())))
                password = secrets.token_urlsafe(24)
                client.post("/api/v1/auth/bootstrap", json={"code": code, "password": password}, headers=origin)
                csrf = client.post("/api/v1/auth/login", json={"password": password}, headers=origin).json()["csrf"]
                descriptor = win32security.GetNamedSecurityInfo(str(data), win32security.SE_FILE_OBJECT,
                                                                win32security.DACL_SECURITY_INFORMATION)
                acl = descriptor.GetSecurityDescriptorDacl()
                everyone = win32security.CreateWellKnownSid(win32security.WinWorldSid, None)
                acl.AddAccessAllowedAce(win32security.ACL_REVISION, win32con.GENERIC_WRITE, everyone)
                win32security.SetNamedSecurityInfo(str(data), win32security.SE_FILE_OBJECT,
                                                   win32security.DACL_SECURITY_INFORMATION, None, None, acl, None)
                try:
                    response = client.post("/api/v1/privacy/deletion-journal", headers={**origin, "X-CSRF-Token": csrf})
                    self.assertEqual(response.status_code, 503)
                    self.assertFalse(root.exists())
                finally:
                    protect_fixture(data)
