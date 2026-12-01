"""HTTP state events require consent, journal binding and a synthetic classifier."""

import json
import sqlite3
import sys
import unittest
import uuid
from contextlib import closing
from datetime import UTC, datetime

import test_ingest_transport_enabled as fixture
from test_windows_active import windows_event

from personalcontext.ingest.deletion.store import append_identity
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class WindowsStateHttpTests(unittest.TestCase):
    setUp = fixture.IngestTransportEnabledTests.setUp
    tearDown = fixture.IngestTransportEnabledTests.tearDown
    create = fixture.IngestTransportEnabledTests.create
    enable_synthetic = fixture.IngestTransportEnabledTests.enable_synthetic
    post = fixture.IngestTransportEnabledTests.post

    def test_prefilter_consent_tombstone_and_duplicate(self):
        device = self.devices[0]
        source = self.create(device, "windows").json()["source_id"]
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event = windows_event(device["device_id"], source) | {"kind": "idle", "payload": {},
            "started_at": now, "ended_at": now, "observed_at": now, "duration_ms": 0, "policy_version": 2}
        self.assertEqual(self.post(device, [event]).status_code, 503)
        self.enable_synthetic()
        before_consent = event | {"kind": "lock", "granularity": "point", "ended_at": None, "duration_ms": None}
        self.assertEqual(self.post(device, [before_consent]).status_code, 403)
        with closing(sqlite3.connect(self.client.app.state.scheduler.writer.path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone(), (0,))
            self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone(), (0,))
        self.assertEqual(self.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False},
                                           headers=self.owner_headers).status_code, 200)
        policy = {"version": 1, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                  "grants": [{"source": source, "scope": "metadata"}]}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event.update(started_at=now, ended_at=now, observed_at=now)
        lock = event | {"kind": "lock", "event_id": str(uuid.uuid4()), "source_event_key": "synthetic-lock"}
        point = lock | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-point",
                        "granularity": "point", "ended_at": None, "duration_ms": None}
        invalid = event | {"payload": {"title": "synthetic-private-canary"}}
        invalid_point = point | {"duration_ms": 0}
        seen = []

        def classify(_device, _origin, body):
            seen.append(json.loads(body))
            return SanitizerContext(private=False, sensitivity="ordinary")

        self.client.app.state.ingest_classifier = classify
        self.assertEqual(self.post(device, [event, lock, point, invalid, invalid_point]).json()["results"],
                         ["accepted", "accepted", "accepted", "rejected", "rejected"])
        self.assertEqual([entry["kind"] for entry in seen[0]], ["idle", "lock", "lock"])
        self.assertNotIn("synthetic-private-canary", json.dumps(seen))
        self.assertEqual(self.post(device, [event, lock, point]).json()["results"],
                         ["duplicate", "duplicate", "duplicate"])
        append_identity(self.client.app.state.deletion_root, event["event_id"], source, event["source_event_key"])
        append_identity(self.client.app.state.deletion_root, point["event_id"], source, point["source_event_key"])
        self.assertEqual(self.post(device, [event, point]).json()["results"], ["rejected", "rejected"])
        with closing(sqlite3.connect(self.client.app.state.scheduler.writer.path)) as connection:
            self.assertEqual(connection.execute("SELECT kind,payload_json FROM events ORDER BY kind").fetchall(),
                             [("idle", "{}"), ("lock", "{}"), ("lock", "{}")])
            self.assertEqual(connection.execute("SELECT ended_at,duration_ms,granularity FROM events WHERE event_id=?",
                                                (point["event_id"],)).fetchone(), (None, None, "point"))
