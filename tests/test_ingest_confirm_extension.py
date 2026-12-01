"""Synthetic extension-origin binding for positive-only confirmation."""

import sys
import unittest
from datetime import UTC, datetime

import test_ingest_transport_enabled as fixture
from test_web_visit_ledger import synthetic_event

ORIGIN = "chrome-extension://" + "a" * 32
OTHER = "chrome-extension://" + "b" * 32


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ExtensionConfirmationTests(unittest.TestCase):
    setUp = fixture.IngestTransportEnabledTests.setUp
    tearDown = fixture.IngestTransportEnabledTests.tearDown
    create = fixture.IngestTransportEnabledTests.create
    enable_synthetic = fixture.IngestTransportEnabledTests.enable_synthetic

    def test_confirmation_remains_bound_to_enrolled_origin(self):
        self.enable_synthetic()
        issued = self.client.post("/api/v1/devices/pairing-codes/extension", headers=self.owner_headers,
                                  json={"scopes": "ingest", "origin": ORIGIN})
        device = self.client.post("/api/v1/devices/enroll", headers={"Origin": ORIGIN},
                                  json={"code": issued.json()["code"]}).json()
        source = self.create(device).json()["source_id"]
        filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [], "allowed_apps": [], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False}, headers=self.owner_headers).status_code, 200)
        policy = {"version": 2, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                  "grants": [{"source": source, "scope": "metadata"}]}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event = synthetic_event(device["device_id"], source) | {"started_at": stamp, "observed_at": stamp}
        headers = {"Origin": ORIGIN, "Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"]}
        self.assertEqual(self.client.post("/api/v1/ingest/batch", json=[event], headers=headers).json()["results"], ["accepted"])
        self.assertEqual(self.client.post("/api/v1/ingest/confirm", json=[event], headers=headers).json(), {"confirmed": [True]})
        self.assertEqual(self.client.post("/api/v1/ingest/confirm", json=[event], headers=headers | {"Origin": OTHER}).status_code, 403)
        self.assertEqual(self.client.post("/api/v1/ingest/confirm", json=[event], headers={k: v for k, v in headers.items() if k != "Origin"}).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/devices/pairing-codes/extension", headers=self.owner_headers,
                                          json={"scopes": "ingest", "origin": OTHER}).status_code, 200)
        self.assertEqual(self.client.post("/api/v1/ingest/confirm", json=[event], headers=headers | {"Origin": OTHER}).status_code, 401)
