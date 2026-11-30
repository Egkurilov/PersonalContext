"""Status reads must not monopolize the writer or outlive privacy changes."""

import sys
import threading
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from types import SimpleNamespace
from unittest.mock import patch

import test_ingest_transport_enabled as fixture

from personalcontext.ingest.deletion.store import append_identity
from personalcontext.jobs import status_snapshot
from personalcontext.jobs.status_visibility import Visibility


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class JobStatusConcurrencyTests(unittest.TestCase):
    setUp = fixture.IngestTransportEnabledTests.setUp
    tearDown = fixture.IngestTransportEnabledTests.tearDown
    create = fixture.IngestTransportEnabledTests.create
    enable_synthetic = fixture.IngestTransportEnabledTests.enable_synthetic

    def prepare(self):
        self.enable_synthetic()
        device = self.devices[0]
        source = self.create(device).json()["source_id"]
        rules = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [],
                 "allowed_apps": [], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=rules, headers=self.owner_headers).status_code, 200)
        now, event = int(time.time()), str(uuid.uuid4())

        def insert(connection):
            job = "event:" + event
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
        return source, event, rules

    def during_scan(self, operation):
        entered, release = threading.Event(), threading.Event()
        original = Visibility.allows

        def slow(visibility, *args):
            entered.set()
            if not release.wait(10):
                raise RuntimeError("Synthetic scan timed out")
            return original(visibility, *args)

        with patch.object(Visibility, "allows", slow), ThreadPoolExecutor(max_workers=2) as pool:
            status = pool.submit(self.client.get, "/api/v1/jobs/status")
            try:
                self.assertTrue(entered.wait(10))
                result = pool.submit(operation).result(timeout=3)
            finally:
                release.set()
            return result, status.result(timeout=10)

    def test_other_writer_operation_completes_during_scan(self):
        self.prepare()
        other, status = self.during_scan(lambda: self.client.get("/api/v1/privacy/filters"))
        self.assertEqual(other.status_code, 200)
        self.assertEqual(status.json()["pending"], 1)

    def test_new_privacy_filter_invalidates_snapshot(self):
        _, _, rules = self.prepare()
        rules.update(version=2, denied_domains=["example.org"])
        updated, status = self.during_scan(lambda: self.client.patch(
            "/api/v1/privacy/filters", json=rules, headers=self.owner_headers))
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(status.status_code, 503)
        self.assertNotIn("pending", status.text)

    def test_new_deletion_marker_invalidates_snapshot(self):
        source, event, _ = self.prepare()
        _, status = self.during_scan(lambda: append_identity(self.client.app.state.deletion_root, event, source, "synthetic"))
        self.assertEqual(status.status_code, 503)
        self.assertNotIn("pending", status.text)

    def test_logout_invalidates_snapshot(self):
        self.prepare()
        logout, status = self.during_scan(lambda: self.client.post(
            "/api/v1/auth/logout", headers=self.owner_headers))
        self.assertEqual(logout.status_code, 204)
        self.assertEqual(status.status_code, 401)
        self.assertNotIn("pending", status.text)

    def test_concurrent_status_reader_is_bounded(self):
        self.prepare()
        other, status = self.during_scan(lambda: self.client.get("/api/v1/jobs/status"))
        self.assertEqual(other.status_code, 503)
        self.assertEqual(status.json()["pending"], 1)

    def test_scan_deadline_releases_reader(self):
        self.prepare()
        clock = iter((0, 181))
        with patch.object(status_snapshot, "time", SimpleNamespace(monotonic=lambda: next(clock, 181))):
            self.assertEqual(self.client.get("/api/v1/jobs/status").status_code, 503)
        self.assertEqual(self.client.get("/api/v1/jobs/status").json()["pending"], 1)
