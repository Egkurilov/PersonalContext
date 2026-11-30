"""The real HTTP path is exercised only with a synthetic trusted classifier."""

import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import test_sources_http as fixture
from jsonschema import Draft202012Validator
from support_ingest_transport import allow_empty_policy
from test_tls_file_acl import protect_fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.store import initialize_store
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestTransportEnabledTests(unittest.TestCase):
    setUp = fixture.SourcesHttpTests.setUp
    create = fixture.SourcesHttpTests.create

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.directory.cleanup()
        if hasattr(self, "journal_directory"):
            self.journal_directory.cleanup()

    def enable_synthetic(self):
        self.journal_directory = tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"])
        parent = Path(self.journal_directory.name)
        root = parent / "journal"
        root.mkdir()
        protect_fixture(parent, root)
        initialize_store(root)
        app = self.client.app
        app.state.deletion_root = root
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        app.state.ingest_classifier = lambda _device, _origin, _body: context
        operation = partial(bind_journal, root=root, token=self.client.cookies.get("pc_session"),
                            csrf=self.owner_headers["X-CSRF-Token"], now=int(time.time()))
        self.assertTrue(self.client.portal.call(partial(app.state.scheduler.writer.submit, operation)))

    def post(self, device, events, claimed=None):
        headers = {"Authorization": "Bearer " + device["token"], "X-Device-Id": claimed or device["device_id"]}
        return self.client.post("/api/v1/ingest/batch", json=events, headers=headers)

    def test_owner_consent_device_binding_duplicate_and_revoke(self):
        self.enable_synthetic()
        first, other = self.devices
        source = self.create(first).json()["source_id"]
        event = synthetic_event(first["device_id"], source)
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event.update(started_at=now, observed_at=now)
        self.assertEqual(self.post(first, [event]).status_code, 403)
        filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [],
                   "allowed_apps": [], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False},
                                           headers=self.owner_headers).status_code, 200)
        policy = {"version": 2, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                  "grants": [{"source": source, "scope": "metadata"}]}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        event.update(policy_version=3, started_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                     observed_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"))
        self.assertEqual(self.post(first, [event], claimed=other["device_id"]).status_code, 401)
        forged = event | {"device_id": other["device_id"]}
        self.assertEqual(self.post(other, [forged]).json()["results"], ["rejected"])
        events = [event | {"event_id": str(uuid.uuid4()), "source_event_key": f"synthetic-{i}"} for i in range(100)]
        barrier = threading.Barrier(3, timeout=10)
        def send():
            barrier.wait()
            return self.post(first, events).json()["results"]
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = [future.result(timeout=30) for future in [pool.submit(send) for _ in range(3)]]
        self.assertEqual(results.count(["accepted"] * 100), 1)
        self.assertEqual(results.count(["duplicate"] * 100), 2)
        conflicting = events[0] | {"payload": events[0]["payload"] | {"title": "Synthetic conflict"}}
        fresh = event | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-new"}
        response = self.post(first, [fresh, events[0], conflicting, forged])
        self.assertEqual(response.json(), {"results": ["accepted", "duplicate", "conflict", "rejected"],
                                           "codes": [None, None, "identity_conflict", "not_permitted"]})
        schema = json.loads(Path("schemas/ingest-result.v1.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator(schema).validate(response.json())
        self.assertEqual(self.client.post(f"/api/v1/devices/{first['device_id']}/revoke", headers=self.owner_headers).status_code, 204)
        self.assertEqual(self.post(first, [event]).status_code, 401)
        with closing(sqlite3.connect(self.client.app.state.scheduler.writer.path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 101)
            self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 101)

    def test_malformed_and_oversized_body_never_echo(self):
        self.enable_synthetic()
        allow_empty_policy(self)
        device = self.devices[0]
        headers = {"Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"],
                   "Content-Type": "application/json"}
        response = self.client.post("/api/v1/ingest/batch", content=b'{"synthetic":"marker"', headers=headers)
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("marker", response.text)
        response = self.client.post("/api/v1/ingest/batch", content=b"x" * (1024 * 1024 + 1), headers=headers)
        self.assertEqual(response.status_code, 413)
