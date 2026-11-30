"""Synthetic media ingestion uses all existing privacy and deletion gates."""

import json
import sqlite3
import sys
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta

import test_ingest_transport_enabled as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.store import append_identity
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class MediaPlayHttpTests(unittest.TestCase):
    setUp = fixture.IngestTransportEnabledTests.setUp
    tearDown = fixture.IngestTransportEnabledTests.tearDown
    create = fixture.IngestTransportEnabledTests.create
    enable_synthetic = fixture.IngestTransportEnabledTests.enable_synthetic
    post = fixture.IngestTransportEnabledTests.post

    def test_prefilter_classification_duplicate_and_tombstone(self):
        device = self.devices[0]
        source = self.create(device).json()["source_id"]
        event = synthetic_event(device["device_id"], source)
        event.update(kind="media_play", granularity="interval", duration_ms=1000)
        event["payload"].update(foreground=True, media_id="synthetic-video", author="Synthetic author")
        self.assertEqual(self.post(device, [event]).status_code, 503)
        self.enable_synthetic()
        filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [],
                   "allowed_apps": [], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False},
                                           headers=self.owner_headers).status_code, 200)
        policy = {"version": 2, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                  "grants": [{"source": source, "scope": "metadata"}]}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        start = datetime.now(UTC)
        event.update(started_at=start.isoformat().replace("+00:00", "Z"),
                     ended_at=(start + timedelta(seconds=1)).isoformat().replace("+00:00", "Z"),
                     observed_at=(start + timedelta(seconds=1)).isoformat().replace("+00:00", "Z"), policy_version=3)
        seen = []

        def classify(_device, _origin, body):
            seen.append(json.loads(body))
            return SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")

        self.client.app.state.ingest_classifier = classify
        invalid = event | {"payload": event["payload"] | {"author": "password=synthetic-canary"}}
        self.assertEqual(self.post(device, [event, invalid]).json()["results"], ["accepted", "rejected"])
        self.assertEqual(len(seen[0]), 1)
        self.assertNotIn("synthetic-canary", json.dumps(seen))
        self.assertEqual(self.post(device, [event]).json()["results"], ["duplicate"])
        self.assertEqual(self.client.get("/api/v1/jobs/status").json()["pending"], 1)
        append_identity(self.client.app.state.deletion_root, event["event_id"], source, event["source_event_key"])
        self.assertEqual(self.post(device, [event]).json()["results"], ["rejected"])
        self.assertEqual(self.client.get("/api/v1/jobs/status").json()["pending"], 0)
        with closing(sqlite3.connect(self.client.app.state.scheduler.writer.path)) as db:
            payload = json.loads(db.execute("SELECT payload_json FROM events").fetchone()[0])
            self.assertEqual(payload["url"], "https://example.org/article")
            self.assertEqual(payload["media_id"], "synthetic-video")
            self.assertNotIn("synthetic-canary", json.dumps(payload))
