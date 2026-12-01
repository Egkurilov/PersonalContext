"""Owner authorization is checked again after journal provisioning."""

import os
import secrets
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from personalcontext.app import create_app
from personalcontext.auth.bootstrap_store import issue_bootstrap
from personalcontext.ingest.deletion.provision.service import provision
from personalcontext.ingest.deletion.store import load_store

ORIGIN = "http://127.0.0.1:17890"


@unittest.skipUnless(sys.platform == "win32", "Windows DPAPI and ACLs are required")
class DeletionProvisionRaceTests(unittest.TestCase):
    def test_logout_during_provisioning_prevents_binding(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, data = Path(directory), Path(directory) / "data"
            data.mkdir()
            protect_fixture(parent, data)
            root = data / "deletion"
            app = create_app(data / "context.db", deletion_root=root)
            origin = {"Origin": ORIGIN}
            with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
                code = client.portal.call(app.state.scheduler.writer.submit, partial(issue_bootstrap, now=int(time.time())))
                password = secrets.token_urlsafe(24)
                client.post("/api/v1/auth/bootstrap", json={"code": code, "password": password}, headers=origin)
                csrf = client.post("/api/v1/auth/login", json={"password": password}, headers=origin).json()["csrf"]
                headers = {**origin, "X-CSRF-Token": csrf}
                entered, release = threading.Event(), threading.Event()

                def delayed(path):
                    entered.set()
                    release.wait(10)
                    provision(path)

                with patch("personalcontext.ingest.deletion.provision.http.provision", side_effect=delayed), \
                        ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(client.post, "/api/v1/privacy/deletion-journal", headers=headers)
                    try:
                        self.assertTrue(entered.wait(5))
                        self.assertEqual(client.post("/api/v1/auth/logout", headers=headers).status_code, 204)
                    finally:
                        release.set()
                    self.assertEqual(future.result(timeout=10).status_code, 409)
                self.assertTrue(app.state.capture_latch.is_paused())
                self.assertEqual(load_store(root)[1].count, 0)
                binding = client.portal.call(app.state.scheduler.writer.submit, lambda c: c.execute(
                    "SELECT value FROM app_metadata WHERE key='deletion:journal_generation'").fetchone())
                self.assertIsNone(binding)

    def test_existing_directory_is_never_replaced_or_cleaned(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, data = Path(directory), Path(directory) / "data"
            data.mkdir()
            root = data / "deletion"
            root.mkdir()
            marker = root / "synthetic-existing"
            marker.write_bytes(b"synthetic-existing-data")
            protect_fixture(parent, data, root, marker)
            app = create_app(data / "context.db", deletion_root=root)
            origin = {"Origin": ORIGIN}
            with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
                code = client.portal.call(app.state.scheduler.writer.submit, partial(issue_bootstrap, now=int(time.time())))
                password = secrets.token_urlsafe(24)
                client.post("/api/v1/auth/bootstrap", json={"code": code, "password": password}, headers=origin)
                csrf = client.post("/api/v1/auth/login", json={"password": password}, headers=origin).json()["csrf"]
                response = client.post("/api/v1/privacy/deletion-journal", headers={**origin, "X-CSRF-Token": csrf})
                self.assertEqual(response.status_code, 503)
                self.assertEqual(marker.read_bytes(), b"synthetic-existing-data")
