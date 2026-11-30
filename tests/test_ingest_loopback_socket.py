"""Exercise guarded ingestion over a real loopback socket with synthetic data."""

import json
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import test_ingest_transport_enabled as fixture
import uvicorn
from support_ingest_socket_batch import check_hundred_retries, check_socket_timeout
from support_ingest_socket_policy import check_denial_and_expiry
from test_sources_http import CANDIDATE, ORIGIN
from test_web_visit_ledger import synthetic_event

from personalcontext.app import create_app
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestLoopbackSocketTests(unittest.TestCase):
    def test_consent_binding_redaction_deduplication_and_revocation(self):
        sample = fixture.IngestTransportEnabledTests(methodName="test_owner_consent_device_binding_duplicate_and_revoke")
        sample.setUp()
        server = thread = sock = None
        closed = False
        try:
            sample.enable_synthetic()
            first, other = sample.devices
            source = sample.create(first).json()["source_id"]
            filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [],
                       "allowed_apps": [], "denied_apps": []}
            self.assertEqual(sample.client.patch("/api/v1/privacy/filters", json=filters,
                                                 headers=sample.owner_headers).status_code, 200)
            self.assertEqual(sample.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False},
                                                 headers=sample.owner_headers).status_code, 200)
            path = Path(sample.directory.name) / "context.db"
            root = sample.client.app.state.deletion_root
            sample.client.__exit__(None, None, None)
            closed = True
            app = create_app(path, deletion_root=root)
            context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
            classified = []
            app.state.ingest_classifier = lambda *_args: classified.append(True) or context
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(("127.0.0.1", 0))
            sock.listen(128)
            port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))
            thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()
            deadline = time.monotonic() + 20
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "Synthetic loopback server did not start")
            self.exercise_socket(port, path, first, other, source, app, classified)
        finally:
            if server is not None:
                server.should_exit = True
            if thread is not None:
                thread.join(15)
            if sock is not None:
                sock.close()
            if not closed:
                sample.client.__exit__(None, None, None)
            sample.directory.cleanup()
            if hasattr(sample, "journal_directory"):
                sample.journal_directory.cleanup()
        self.assertFalse(thread.is_alive(), "Synthetic loopback server did not stop")

    def exercise_socket(self, port, path, first, other, source, app, classified):
        stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event = synthetic_event(first["device_id"], source) | {"started_at": stamp, "observed_at": stamp}
        event["payload"]["url"] = "https://" + "synthetic-user:synthetic-pass@" + "example.org/article?tracking=synthetic"
        device = {"Authorization": "Bearer " + first["token"], "X-Device-Id": first["device_id"]}
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"Host": "127.0.0.1:17890"},
                          trust_env=False, timeout=15) as client:
            self.assertEqual(client.post("/api/v1/ingest/batch", json=[event], headers=device).status_code, 403)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
            login = client.post("/api/v1/auth/login", json={"password": CANDIDATE}, headers={"Origin": ORIGIN})
            self.assertEqual(login.status_code, 200)
            owner = {"Origin": ORIGIN, "X-CSRF-Token": login.json()["csrf"]}
            policy = {"version": 2, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                      "grants": [{"source": source, "scope": "metadata"}]}
            self.assertEqual(client.patch("/api/v1/privacy/policy", json=policy, headers=owner).status_code, 200)
            check_socket_timeout(self, port, path, device, classified, app)
            stale = (datetime.now(UTC) - timedelta(seconds=2)).isoformat().replace("+00:00", "Z")
            event.update(started_at=stale, observed_at=stale)
            self.assertEqual(client.post("/api/v1/ingest/batch", json=[event], headers=device).json()["results"], ["rejected"])
            stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
            event.update(started_at=stamp, observed_at=stamp)
            forged = device | {"X-Device-Id": other["device_id"]}
            self.assertEqual(client.post("/api/v1/ingest/batch", json=[event], headers=forged).status_code, 401)
            node = subprocess.run(["node", "tests/support_ingest_node_client.mjs"],
                                  input=json.dumps({"port": port, "device": first["device_id"],
                                                    "token": first["token"], "event": event}),
                                  capture_output=True, text=True, timeout=20, check=False)
            self.assertEqual(node.returncode, 0, node.stderr)
            self.assertEqual(json.loads(node.stdout), {"results": ["accepted"], "codes": [None]})
            response = client.post("/api/v1/ingest/batch", json=[event], headers=device)
            self.assertEqual(response.json()["results"], ["duplicate"])
            self.assertNotIn("synthetic-pass", response.text)
            check_hundred_retries(self, port, path, device, event, app, first)
            check_denial_and_expiry(self, app, client, owner, source, device, event, classified)
            self.assertEqual(client.post(f"/api/v1/devices/{first['device_id']}/revoke", headers=owner).status_code, 204)
            self.assertEqual(client.post("/api/v1/ingest/batch", json=[event], headers=device).status_code, 401)
        with closing(sqlite3.connect(path)) as connection:
            rows = connection.execute("SELECT payload_json FROM events").fetchall()
            self.assertEqual(len(rows), 101)
            self.assertEqual(json.loads(rows[0][0])["url"], "https://example.org/article")
            self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 101)
