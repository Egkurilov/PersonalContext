"""The status scan must not expose events which expire while it runs."""

import sys
import time
import unittest
import uuid
from functools import partial
from types import SimpleNamespace
from unittest.mock import patch

import test_ingest_transport_enabled as fixture

from personalcontext.jobs import status_counts


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class JobStatusScanExpiryTests(unittest.TestCase):
    setUp = fixture.IngestTransportEnabledTests.setUp
    tearDown = fixture.IngestTransportEnabledTests.tearDown
    create = fixture.IngestTransportEnabledTests.create
    enable_synthetic = fixture.IngestTransportEnabledTests.enable_synthetic

    def test_expiry_and_clock_rollback_during_scan_fail_closed(self):
        self.enable_synthetic()
        device = self.devices[0]
        source = self.create(device).json()["source_id"]
        filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [],
                   "allowed_apps": [], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        now = int(time.time())
        event, job = str(uuid.uuid4()), "event:" + str(uuid.uuid4())

        def insert(connection):
            connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,'pending')",
                               (job, "event.normalize.v1"))
            connection.execute("INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,"
                "kind,started_at,observed_at,timezone,granularity,quality,policy_version,consent_scope,"
                "payload_json,provenance_json,received_at,expires_at,job_key) VALUES (?,?,?,'synthetic',?,"
                "'web_visit','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z','UTC','point','measured',"
                "1,'metadata',?,'{}',?,?,?)", (event, device["device_id"], source, b"x" * 32,
                '{"domain":"example.org","url":"https://example.org/article","title":"Synthetic"}',
                now - 1, now + 300, job))

        self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit, insert))
        self.assertEqual(self.client.get("/api/v1/jobs/status").json()["pending"], 1)
        for finished in (now - 5, now + 301):
            with patch.object(status_counts, "time", SimpleNamespace(time=lambda instant=finished: instant)):
                response = self.client.get("/api/v1/jobs/status")
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("pending", response.text)
        value = self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit,
            lambda c: c.execute("SELECT value FROM app_metadata WHERE key='jobs.status.clock.v1'").fetchone()[0]))
        self.assertEqual(value, str(now + 301))
