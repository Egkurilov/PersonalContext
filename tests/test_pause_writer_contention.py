"""The authenticated stop switch must not wait for a busy SQLite writer."""

import asyncio
import secrets
import sqlite3
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from personalcontext.app import create_app
from personalcontext.auth.bootstrap_store import issue_bootstrap
from personalcontext.jobs.capture_commit import submit_capture
from personalcontext.privacy.owner_http.pause_auth import _check
from personalcontext.storage.initialize import initialize_database

ORIGIN = "http://127.0.0.1:17890"


class PauseWriterContentionTests(unittest.TestCase):
    def test_only_authorized_pause_interrupts_busy_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "context.db"
            initialize_database(path)
            with closing(sqlite3.connect(path)) as connection:
                code = issue_bootstrap(connection, int(time.time()))
                connection.execute("CREATE TABLE synthetic_capture(value INTEGER)")
                connection.commit()
            app = create_app(path)
            with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
                origin = {"Origin": ORIGIN}
                password = secrets.token_urlsafe(24)
                client.post("/api/v1/auth/bootstrap", json={"code": code, "password": password}, headers=origin)
                csrf = client.post("/api/v1/auth/login", json={"password": password}, headers=origin).json()["csrf"]
                session = client.cookies.get("pc_session")
                with closing(sqlite3.connect(path)) as connection:
                    issued, seen = connection.execute("SELECT issued_at,last_seen FROM owner_sessions").fetchone()
                with patch("personalcontext.privacy.owner_http.pause_auth.time.time", return_value=issued + 1):
                    self.assertTrue(_check(path, session, csrf))
                    self.assertFalse(_check(path, session, "invalid"))
                with patch("personalcontext.privacy.owner_http.pause_auth.time.time", return_value=issued + 1800):
                    self.assertFalse(_check(path, session, csrf))
                with closing(sqlite3.connect(path)) as connection:
                    self.assertEqual(connection.execute("SELECT last_seen FROM owner_sessions").fetchone()[0], seen)
                latch = app.state.capture_latch
                latch.resume_if_unchanged(latch.generation())
                entered, release = threading.Event(), threading.Event()

                def busy(connection):
                    connection.execute("INSERT INTO synthetic_capture VALUES (1)")
                    entered.set()
                    release.wait(15)
                    return True

                loop = app.state.loop
                writer_job = asyncio.run_coroutine_threadsafe(
                    submit_capture(app.state.scheduler.writer, latch, busy, lambda _connection: True), loop)
                try:
                    self.assertTrue(entered.wait(5))
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        invalid = pool.submit(client.post, "/api/v1/privacy/pause",
                                              headers={**origin, "X-CSRF-Token": "invalid"})
                        self.assertEqual(invalid.result(timeout=5).status_code, 403)
                        self.assertFalse(latch.is_paused())
                        valid = pool.submit(client.post, "/api/v1/privacy/pause",
                                            headers={**origin, "X-CSRF-Token": csrf})
                        deadline = time.monotonic() + 5
                        while not latch.is_paused() and time.monotonic() < deadline:
                            threading.Event().wait(0.01)
                        self.assertTrue(latch.is_paused())
                        release.set()
                        self.assertEqual(valid.result(timeout=5).status_code, 204)
                finally:
                    release.set()
                    self.assertIsNone(writer_job.result(timeout=5))
                with closing(sqlite3.connect(path)) as connection:
                    self.assertEqual(connection.execute("SELECT count(*) FROM synthetic_capture").fetchone()[0], 0)
                self.assertTrue(latch.resume_if_unchanged(latch.generation()))
                with patch("personalcontext.privacy.owner_http.pause_auth._check", side_effect=sqlite3.OperationalError):
                    response = client.post("/api/v1/privacy/pause", headers={**origin, "X-CSRF-Token": csrf})
                self.assertEqual(response.status_code, 503)
                self.assertTrue(latch.is_paused())
                self.assertEqual(client.post("/api/v1/auth/logout", headers={**origin, "X-CSRF-Token": csrf}).status_code, 204)
                self.assertFalse(_check(path, session, csrf))
