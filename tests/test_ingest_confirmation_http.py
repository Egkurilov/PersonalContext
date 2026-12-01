"""Synthetic device confirmation exposes only exact committed results."""

import sqlite3
import sys
import unittest
import uuid
from contextlib import closing
from datetime import UTC, datetime

import test_ingest_transport_enabled as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.store import append_identity
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestConfirmationHttpTests(unittest.TestCase):
    setUp = fixture.IngestTransportEnabledTests.setUp
    tearDown = fixture.IngestTransportEnabledTests.tearDown
    create = fixture.IngestTransportEnabledTests.create
    enable_synthetic = fixture.IngestTransportEnabledTests.enable_synthetic
    post = fixture.IngestTransportEnabledTests.post

    def confirm(self, device, events, claimed=None):
        headers = {"Authorization": "Bearer " + device["token"], "X-Device-Id": claimed or device["device_id"]}
        return self.client.post("/api/v1/ingest/confirm", json=events, headers=headers)

    def test_disabled_by_default(self):
        response = self.confirm(self.devices[0], [])
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"error": "ingest_unavailable"})

    def configure(self):
        self.enable_synthetic()
        first, other = self.devices
        source = self.create(first).json()["source_id"]
        filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [],
                   "allowed_apps": [], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False},
                                           headers=self.owner_headers).status_code, 200)
        policy = {"version": 2, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                  "grants": [{"source": source, "scope": "metadata"}]}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event = synthetic_event(first["device_id"], source) | {"policy_version": 3, "started_at": now, "observed_at": now}
        return first, other, source, event

    def test_exact_match_only_no_writes_and_journal_controls(self):
        first, other, source, event = self.configure()
        missing = event | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-missing"}
        self.assertEqual(self.confirm(first, [event, missing]).json(), {"confirmed": [False, False]})
        self.assertEqual(self.post(first, [event]).json()["results"], ["accepted"])
        conflict = event | {"payload": event["payload"] | {"title": "Synthetic other"}}
        response = self.confirm(first, [event, missing, conflict])
        self.assertEqual(response.json(), {"confirmed": [True, False, False]})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertNotIn("Synthetic", response.text)
        self.assertEqual(self.confirm(first, [event], claimed=other["device_id"]).status_code, 401)
        forged = event | {"device_id": other["device_id"]}
        self.assertEqual(self.confirm(other, [forged]).json(), {"confirmed": [False]})
        original = self.client.app.state.ingest_classifier
        self.client.app.state.ingest_classifier = lambda *_args: SanitizerContext(private=True, sensitivity="ordinary")
        try:
            self.assertEqual(self.confirm(first, [event]).status_code, 403)
        finally:
            self.client.app.state.ingest_classifier = original
        append_identity(self.client.app.state.deletion_root, event["event_id"], source, event["source_event_key"])
        self.assertEqual(self.confirm(first, [event]).json(), {"confirmed": [False]})
        self.assertEqual(self.client.post(f"/api/v1/devices/{first['device_id']}/revoke", headers=self.owner_headers).status_code, 204)
        self.assertEqual(self.confirm(first, [event]).status_code, 401)
        with closing(sqlite3.connect(self.client.app.state.scheduler.writer.path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
