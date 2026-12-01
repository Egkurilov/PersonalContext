"""Exercise owner policy routes against the running app's synthetic internal writer."""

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


class AppPolicyInternalIngestTests(unittest.TestCase):
    setUp = fixture.SourcesHttpTests.setUp
    tearDown = fixture.SourcesHttpTests.tearDown
    create = fixture.SourcesHttpTests.create

    def test_default_deny_override_and_expired_policy_do_not_persist(self):
        device = self.devices[0]
        source = self.create(device).json()["source_id"]
        filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [],
                   "allowed_apps": [], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False},
                                           headers=self.owner_headers).status_code, 200)
        event = synthetic_event(device["device_id"], source)
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")

        def send(version, timestamp=None, key="synthetic-sequence"):
            stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
            value = event | {"event_id": str(uuid.uuid4()), "source_event_key": key,
                             "started_at": stamp, "observed_at": stamp, "policy_version": version}
            app = self.client.app
            options = {} if timestamp is None else {"clock": lambda: datetime.fromtimestamp(timestamp, UTC)}
            operation = partial(submit_visit_batch, app.state.scheduler.writer, app.state.capture_latch,
                                device["token"], device["device_id"], json.dumps([value]).encode(), context, **options)
            return self.client.portal.call(operation)

        def counts():
            with closing(sqlite3.connect(self.client.app.state.scheduler.writer.path)) as connection:
                return (connection.execute("SELECT count(*) FROM events").fetchone()[0],
                        connection.execute("SELECT count(*) FROM jobs").fetchone()[0])

        self.assertEqual(send(2), ["rejected"])
        self.assertEqual(counts(), (0, 0))
        policy = {"version": 2, "paused": False, "ttl": 600, "allowed": [source], "denied": [source],
                  "grants": [{"source": source, "scope": "metadata"}]}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        self.assertEqual(send(3), ["rejected"])
        self.assertEqual(counts(), (0, 0))
        policy.update(version=3, denied=[])
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        self.assertEqual(send(4), ["accepted"])
        current = self.client.get("/api/v1/privacy/policy").json()
        self.assertEqual(send(4, current["expires_at"], "expired-event"), ["rejected"])
        self.assertEqual(counts(), (1, 1))
        self.assertTrue(self.client.app.state.capture_latch.is_paused())
