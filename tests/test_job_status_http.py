import secrets
import sqlite3
import tempfile
import time
import unittest
import uuid
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from personalcontext.app import create_app
from personalcontext.auth.bootstrap_store import issue_bootstrap
from personalcontext.storage.initialize import initialize_database

ORIGIN = "http://127.0.0.1:17890"


class JobStatusHttpTests(unittest.TestCase):
    def test_unbound_profile_with_event_jobs_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate = secrets.token_urlsafe(18)
            path = Path(directory) / "context.db"
            initialize_database(path)
            now = int(time.time())
            device, source = str(uuid.uuid4()), str(uuid.uuid4())
            with closing(sqlite3.connect(path)) as connection:
                code = issue_bootstrap(connection, now)
                connection.execute("INSERT INTO devices(device_id,token_hash,scope_mask,created_at) VALUES (?,?,1,1)",
                                   (device, b"x" * 32))
                connection.execute("INSERT INTO sources VALUES (?,?,?,0,1,1,1)", (source, device, "browser"))
                states = (("pending", now - 1), ("pending", now + 300), ("running", now + 300),
                          ("done", now + 300), ("failed", now + 300))
                for index, (status, expiry) in enumerate(states):
                    event_id = str(uuid.uuid4())
                    key = "event:" + event_id
                    connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,?)",
                                       (key, "event.normalize.v1", status))
                    connection.execute("INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,"
                                       "kind,started_at,observed_at,timezone,granularity,quality,policy_version,"
                                       "consent_scope,payload_json,provenance_json,received_at,expires_at,job_key) "
                                       "VALUES (?,?,?,?,?,'web_visit','2026-01-01T00:00:00Z',"
                                       "'2026-01-01T00:00:00Z','UTC','point','measured',1,'metadata',"
                                       "'{}','{}',?,?,?)", (event_id, device, source, f"fixture-{index}", b"a" * 32,
                                                                now - 1000, expiry, key))
                connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,'pending')",
                                   ("event:" + str(uuid.uuid4()), "event.normalize.v1"))
                connection.commit()
            with TestClient(create_app(path), base_url=ORIGIN, client=("127.0.0.1", 1234)) as client:
                headers = {"Origin": ORIGIN}
                self.assertEqual(client.post("/api/v1/auth/bootstrap", json={"code": code, "password": candidate},
                                             headers=headers).status_code, 204)
                self.assertEqual(client.post("/api/v1/auth/login", json={"password": candidate}, headers=headers).status_code, 200)
                self.assertEqual(client.get("/api/v1/jobs/status").status_code, 503)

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
                self.assertEqual(response.json(), {"scope": "unexpired_event_normalization", "pending": 0,
                                                   "running": 0, "done": 0, "failed": 0, "handler_registered": False})
                self.assertNotIn("synthetic-secret", response.text)
                self.assertNotIn("synthetic-sensitive-kind", response.text)
                async def register():
                    async def handler(_key, _token):
                        return True
                    client.app.state.scheduler.leased_handlers["event.normalize.v1"] = handler
                client.portal.call(register)
                self.assertIs(client.get("/api/v1/jobs/status").json()["handler_registered"], True)
                async def unregister():
                    client.app.state.scheduler.leased_handlers.clear()
                client.portal.call(unregister)
                self.assertIs(client.get("/api/v1/jobs/status").json()["handler_registered"], False)
                self.assertEqual(client.get("/api/v1/jobs/status?foo=secret").status_code, 400)
                client.cookies.clear()
                self.assertEqual(client.get("/api/v1/jobs/status").status_code, 401)
