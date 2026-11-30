"""Observed status expiry must not reverse across sessions and app restarts."""

import secrets
import sqlite3
import tempfile
import time
import unittest
import uuid
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from personalcontext.app import create_app
from personalcontext.auth.bootstrap_store import issue_bootstrap
from personalcontext.jobs import status_http, status_writer
from personalcontext.storage.initialize import initialize_database

ORIGIN = "http://127.0.0.1:17890"


class JobStatusClockTests(unittest.TestCase):
    def test_observed_clock_rollback_denied_after_restart_with_another_session(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "context.db"
            initialize_database(path)
            now = int(time.time())
            device, source, event = (str(uuid.uuid4()) for _ in range(3))
            key = "event:" + event
            with closing(sqlite3.connect(path)) as connection:
                code = issue_bootstrap(connection, now)
                connection.execute("INSERT INTO devices(device_id,token_hash,scope_mask,created_at) VALUES (?,?,1,1)",
                                   (device, b"x" * 32))
                connection.execute("INSERT INTO sources VALUES (?,?,?,0,1,1,1)", (source, device, "browser"))
                connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,'pending')",
                                   (key, "event.normalize.v1"))
                connection.execute("INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,"
                                   "kind,started_at,observed_at,timezone,granularity,quality,policy_version,"
                                   "consent_scope,payload_json,provenance_json,received_at,expires_at,job_key) "
                                   "VALUES (?,?,?,'fixture',?,'web_visit','2026-01-01T00:00:00Z',"
                                   "'2026-01-01T00:00:00Z','UTC','point','measured',1,'metadata',"
                                   "'{}','{}',?,?,?)", (event, device, source, b"a" * 32, now - 1, now + 5, key))
                connection.commit()
            candidate = secrets.token_urlsafe(18)
            app = create_app(path)
            with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1234)) as client:
                headers = {"Origin": ORIGIN}
                self.assertEqual(client.post("/api/v1/auth/bootstrap", json={"code": code, "password": candidate},
                                             headers=headers).status_code, 204)
                self.assertEqual(client.post("/api/v1/auth/login", json={"password": candidate}, headers=headers).status_code, 200)
                saved_session = client.cookies.get("pc_session")
                self.assertEqual(client.post("/api/v1/auth/login", json={"password": candidate}, headers=headers).status_code, 200)
                with (patch.object(status_http, "time", SimpleNamespace(time=lambda: now + 6)),
                      patch.object(status_writer, "_now", return_value=now + 6)):
                    self.assertEqual(client.get("/api/v1/jobs/status").json()["pending"], 0)
            with TestClient(create_app(path), base_url=ORIGIN, client=("127.0.0.1", 1234)) as restarted:
                restarted.cookies.set("pc_session", saved_session, domain="127.0.0.1", path="/")
                with (patch.object(status_http, "time", SimpleNamespace(time=lambda: now + 3)),
                      patch.object(status_writer, "_now", return_value=now + 3)):
                    self.assertEqual(restarted.get("/api/v1/jobs/status").status_code, 503)
