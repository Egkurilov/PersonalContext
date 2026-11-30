"""Current owner exclusions constrain synthetic historical job counts."""

import sys
import unittest
import uuid
from datetime import UTC, datetime
from functools import partial

import test_ingest_transport_enabled as fixture
from test_web_visit_ledger import synthetic_event
from test_windows_active import windows_event

from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class JobStatusFilterTests(unittest.TestCase):
    setUp = fixture.IngestTransportEnabledTests.setUp
    tearDown = fixture.IngestTransportEnabledTests.tearDown
    create = fixture.IngestTransportEnabledTests.create
    enable_synthetic = fixture.IngestTransportEnabledTests.enable_synthetic
    post = fixture.IngestTransportEnabledTests.post

    def test_current_exclusions_apply_but_pause_and_withdrawal_keep_history(self):
        self.enable_synthetic()
        device = self.devices[0]
        sources = [self.create(device, kind).json()["source_id"] for kind in ("browser", "browser", "windows", "windows")]
        filters = {"version": 1, "allowed_domains": ["example.org", "example.net"], "denied_domains": [],
                   "allowed_apps": ["reader.exe"], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        for source in sources:
            self.assertEqual(self.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False},
                                               headers=self.owner_headers).status_code, 200)
        grants = [{"source": source, "scope": "metadata"} for source in sources]
        policy = {"version": 2, "paused": False, "ttl": 600, "allowed": sources, "denied": [], "grants": grants}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        self.client.app.state.ingest_classifier = lambda *_: SanitizerContext(
            allowed_domains=frozenset({"example.org", "example.net"}), allowed_apps=frozenset({"reader.exe"}),
            private=False, sensitivity="ordinary")
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        first = synthetic_event(device["device_id"], sources[0]) | {"started_at": now, "observed_at": now}
        second = synthetic_event(device["device_id"], sources[1]) | {"started_at": now, "observed_at": now,
            "payload": {"domain": "example.net", "url": "https://example.net/article", "title": "Synthetic"}}
        state = windows_event(device["device_id"], sources[2]) | {"kind": "idle", "payload": {},
            "event_id": str(uuid.uuid4()), "started_at": now, "ended_at": now, "observed_at": now, "duration_ms": 0}
        app = windows_event(device["device_id"], sources[3]) | {
            "started_at": now, "ended_at": now, "observed_at": now, "duration_ms": 0}
        self.assertEqual(self.post(device, [first, second, state, app]).json()["results"], ["accepted"] * 4)
        self.assertEqual(self.client.get("/api/v1/jobs/status").json()["pending"], 3)
        filters.update(version=3, denied_domains=["example.org"])
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/jobs/status").json()["pending"], 2)
        policy.update(version=4, paused=True, denied=[sources[1]])
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/jobs/status").json()["pending"], 1)
        filters.update(version=5, denied_domains=[])
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        policy.update(version=6, allowed=[], denied=[], grants=[])
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/jobs/status").json()["pending"], 3)
        filters.update(version=7, allowed_domains=["example.org"])
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/jobs/status").json()["pending"], 2)
        filters.update(version=8, allowed_domains=["example.org", "example.net"], denied_apps=["reader.exe"])
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/jobs/status").json()["pending"], 2)

        def corrupt_filter(connection):
            connection.execute("INSERT INTO privacy_filter_rules(kind,value) VALUES ('allowed_apps','INVALID APP')")

        self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit, corrupt_filter))
        self.assertEqual(self.client.get("/api/v1/jobs/status").status_code, 503)
