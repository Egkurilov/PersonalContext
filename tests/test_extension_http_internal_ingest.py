"""HTTP extension enrollment and the guarded synthetic writer share one app database."""

import json
import sqlite3
import unittest
import uuid
from contextlib import closing
from datetime import UTC, datetime
from functools import partial

import test_sources_http as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.visit.batch import submit_visit_batch
from personalcontext.privacy.sanitizer.rules import SanitizerContext

ORIGIN = "chrome-extension://" + "a" * 32
OTHER = "chrome-extension://" + "b" * 32


class ExtensionHttpInternalIngestTests(unittest.TestCase):
    setUp = fixture.SourcesHttpTests.setUp
    tearDown = fixture.SourcesHttpTests.tearDown
    create = fixture.SourcesHttpTests.create

    def test_extension_origin_and_revocation_on_internal_batch(self):
        issue = self.client.post("/api/v1/devices/pairing-codes/extension", headers=self.owner_headers,
                                 json={"scopes": "ingest,config", "origin": ORIGIN})
        self.assertEqual(issue.status_code, 200)
        code = issue.json()["code"]
        response = self.client.post("/api/v1/devices/enroll", headers={"Origin": ORIGIN}, json={"code": code})
        self.assertEqual(response.status_code, 200)
        device = response.json()
        self.assertEqual(self.client.post("/api/v1/devices/enroll", headers={"Origin": ORIGIN}, json={"code": code}).status_code, 401)
        source = self.create(device).json()["source_id"]
        event = synthetic_event(device["device_id"], source)
        app = self.client.app
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")

        def submit(origin, events):
            operation = partial(submit_visit_batch, app.state.scheduler.writer, app.state.capture_latch,
                                device["token"], device["device_id"], json.dumps(events).encode(), context, origin=origin)
            return self.client.portal.call(operation)

        self.assertEqual(submit(ORIGIN, [event]), ["rejected"])
        filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [],
                   "allowed_apps": [], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False},
                                           headers=self.owner_headers).status_code, 200)
        policy = {"version": 2, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                  "grants": [{"source": source, "scope": "metadata"}]}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event.update(policy_version=3, started_at=now, observed_at=now)
        self.assertEqual(submit(None, [event]), ["rejected"])
        self.assertEqual(submit(OTHER, [event]), ["rejected"])
        self.assertEqual(submit(ORIGIN, [event]), ["accepted"])
        self.assertEqual(submit(ORIGIN, [event]), ["duplicate"])
        self.assertEqual(self.client.post(f"/api/v1/devices/{device['device_id']}/revoke", headers=self.owner_headers).status_code, 204)
        new_event = event | {"event_id": str(uuid.uuid4()), "source_event_key": "after-revoke"}
        self.assertEqual(submit(ORIGIN, [new_event]), ["rejected"])
        with closing(sqlite3.connect(app.state.scheduler.writer.path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
