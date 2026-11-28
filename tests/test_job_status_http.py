import secrets
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from personalcontext.app import create_app
from personalcontext.auth.bootstrap_store import issue_bootstrap
from personalcontext.storage.initialize import initialize_database

ORIGIN = "http://127.0.0.1:17890"


class JobStatusHttpTests(unittest.TestCase):
    def test_status_is_owner_only_and_never_returns_job_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate = secrets.token_urlsafe(18)
            path = Path(directory) / "context.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                code = issue_bootstrap(connection, int(time.time()))
                for status in ("pending", "running", "done", "failed"):
                    connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,?)",
                                       ("synthetic-secret-" + status, "synthetic-sensitive-kind", status))
                connection.commit()
            with TestClient(create_app(path), base_url=ORIGIN, client=("127.0.0.1", 1234)) as client:
                self.assertEqual(client.get("/api/v1/jobs/status").status_code, 401)
                headers = {"Origin": ORIGIN}
                self.assertEqual(client.post("/api/v1/auth/bootstrap", json={"code": code, "password": candidate},
                                             headers=headers).status_code, 204)
                self.assertEqual(client.post("/api/v1/auth/login", json={"password": candidate}, headers=headers).status_code, 200)
                response = client.get("/api/v1/jobs/status")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertEqual(response.json(), {"pending": 1, "running": 1, "done": 1, "failed": 1})
                self.assertNotIn("synthetic-secret", response.text)
                self.assertNotIn("synthetic-sensitive-kind", response.text)
                self.assertEqual(client.get("/api/v1/jobs/status?foo=secret").status_code, 400)
                client.cookies.clear()
                self.assertEqual(client.get("/api/v1/jobs/status").status_code, 401)
