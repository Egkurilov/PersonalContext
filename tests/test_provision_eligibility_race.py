"""A delayed filesystem check cannot return stale owner or profile state."""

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

ORIGIN = "http://127.0.0.1:17890"


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ProvisionEligibilityRaceTests(unittest.TestCase):
    def exercise(self, *, logout):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent = Path(directory)
            data = parent / "data"
            data.mkdir()
            protect_fixture(parent, data)
            app = create_app(data / "context.db", deletion_root=data / "deletion")
            with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
                code = client.portal.call(app.state.scheduler.writer.submit, partial(issue_bootstrap, now=int(time.time())))
                password = secrets.token_urlsafe(24)
                client.post("/api/v1/auth/bootstrap", json={"code": code, "password": password}, headers={"Origin": ORIGIN})
                csrf = client.post("/api/v1/auth/login", json={"password": password}, headers={"Origin": ORIGIN}).json()["csrf"]
                started, release = threading.Event(), threading.Event()

                def delayed(_root):
                    started.set()
                    if not release.wait(5):
                        raise RuntimeError("synthetic timeout")
                    return "ready"

                try:
                    with (patch("personalcontext.ingest.deletion.provision.directory_async.directory_state", side_effect=delayed),
                          ThreadPoolExecutor(max_workers=1) as pool):
                        future = pool.submit(client.get, "/api/v1/privacy/deletion-journal/eligibility")
                        self.assertTrue(started.wait(5))
                        if logout:
                            response = client.post("/api/v1/auth/logout", headers={"Origin": ORIGIN, "X-CSRF-Token": csrf})
                            self.assertEqual(response.status_code, 204)
                        else:
                            client.portal.call(app.state.scheduler.writer.submit, lambda c: c.execute(
                                "INSERT INTO jobs(idempotency_key,kind,status) VALUES ('synthetic','fixture','pending')"))
                        release.set()
                        response = future.result(timeout=5)
                    if logout:
                        self.assertEqual(response.status_code, 401)
                    else:
                        self.assertEqual(response.json(), {"state": "nonempty"})
                finally:
                    release.set()

    def test_owner_revocation_is_rechecked_after_filesystem(self):
        self.exercise(logout=True)

    def test_profile_change_is_rechecked_after_filesystem(self):
        self.exercise(logout=False)
