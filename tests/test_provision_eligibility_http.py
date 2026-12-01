"""Owner-only journal setup availability is a preliminary synthetic snapshot."""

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
from personalcontext.storage.initialize import initialize_database

ORIGIN = "http://127.0.0.1:17890"


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ProvisionEligibilityHttpTests(unittest.TestCase):
    def exercise(self, *, legacy=False, occupied=False, nonempty=False):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent = Path(directory)
            data = parent / "data"
            data.mkdir()
            protect_fixture(parent, data)
            database, root = data / "context.db", data / "deletion"
            if legacy:
                initialize_database(database)
            app = create_app(database, deletion_root=root)
            with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
                path = "/api/v1/privacy/deletion-journal/eligibility"
                self.assertEqual(client.get(path).status_code, 401)
                code = client.portal.call(app.state.scheduler.writer.submit, partial(issue_bootstrap, now=int(time.time())))
                password = secrets.token_urlsafe(24)
                self.assertEqual(client.post("/api/v1/auth/bootstrap", json={"code": code, "password": password},
                                             headers={"Origin": ORIGIN}).status_code, 204)
                self.assertEqual(client.post("/api/v1/auth/login", json={"password": password},
                                             headers={"Origin": ORIGIN}).status_code, 200)
                if occupied:
                    root.mkdir()
                if nonempty:
                    client.portal.call(app.state.scheduler.writer.submit, lambda c: c.execute(
                        "INSERT INTO jobs(idempotency_key,kind,status) VALUES ('synthetic','fixture','pending')"))
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["cache-control"], "no-store")
                expected = "not_fresh" if legacy else "nonempty" if nonempty else "occupied" if occupied else "ready"
                self.assertEqual(response.json(), {"state": expected})
                self.assertTrue(app.state.capture_latch.is_paused())

    def test_new_empty_profile(self):
        self.exercise()

    def test_existing_profile(self):
        self.exercise(legacy=True)

    def test_existing_directory(self):
        self.exercise(occupied=True)

    def test_nonempty_profile(self):
        self.exercise(nonempty=True)
