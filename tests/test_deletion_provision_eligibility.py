"""Ineligible profiles must not create a partial journal directory."""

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
class ProvisionEligibilityTests(unittest.TestCase):
    def test_unattached_work_or_unknown_table_does_not_create_directory(self):
        from test_tls_file_acl import protect_fixture

        for sql in ("INSERT INTO jobs(idempotency_key,kind,status) VALUES ('synthetic','synthetic','pending')",
                    "CREATE TABLE synthetic_derived (value TEXT)"):
            with self.subTest(sql=sql), tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
                parent, data = Path(directory), Path(directory) / "data"
                data.mkdir()
                protect_fixture(parent, data)
                root = data / "deletion"
                app = create_app(data / "context.db", deletion_root=root)
                with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
                    code = client.portal.call(app.state.scheduler.writer.submit,
                                              partial(issue_bootstrap, now=int(time.time())))
                    password = secrets.token_urlsafe(24)
                    origin = {"Origin": ORIGIN}
                    client.post("/api/v1/auth/bootstrap", json={"code": code, "password": password}, headers=origin)
                    csrf = client.post("/api/v1/auth/login", json={"password": password}, headers=origin).json()["csrf"]
                    client.portal.call(app.state.scheduler.writer.submit, lambda c, command=sql: c.execute(command))
                    response = client.post("/api/v1/privacy/deletion-journal",
                                           headers={**origin, "X-CSRF-Token": csrf})
                    self.assertEqual(response.status_code, 409)
                    self.assertFalse(root.exists())
