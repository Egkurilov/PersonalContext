"""Synthetic HTTP backpressure before authorization and before commit."""

import asyncio
import sqlite3
import sys
import threading
import unittest
from contextlib import closing
from datetime import UTC, datetime
from unittest.mock import patch

import test_ingest_transport_enabled as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.jobs.queue_admission import WriterOverloaded


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestOverloadTests(unittest.TestCase):
    setUp = fixture.IngestTransportEnabledTests.setUp
    tearDown = fixture.IngestTransportEnabledTests.tearDown
    create = fixture.IngestTransportEnabledTests.create
    enable_synthetic = fixture.IngestTransportEnabledTests.enable_synthetic
    post = fixture.IngestTransportEnabledTests.post
    def exercise(self, phase, *, pause_after=False, pause_during=False, classifier_failure=False):
        self.enable_synthetic()
        device = self.devices[0]
        source = self.create(device).json()["source_id"]
        filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [],
                   "allowed_apps": [], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False},
                                           headers=self.owner_headers).status_code, 200)
        policy = {"version": 2, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                  "grants": [{"source": source, "scope": "metadata"}]}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        event = synthetic_event(device["device_id"], source)
        stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event.update(started_at=stamp, observed_at=stamp)
        app, writer = self.client.app, self.client.app.state.scheduler.writer
        if classifier_failure:
            def fail(*_args):
                raise WriterOverloaded("synthetic")
            app.state.ingest_classifier = fail
            response = self.post(device, [event])
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"error": "ingest_unavailable"})
            self.assertTrue(app.state.capture_latch.is_paused())
            with closing(sqlite3.connect(writer.path)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
            return
        app.state.scheduler.poll_interval = 60
        original_capacity = writer.queue.maxsize
        writer.queue.maxsize = 1
        started, release = threading.Event(), threading.Event()
        futures, calls = [], 0
        original = writer.submit_rejectable
        def blocker(_connection):
            started.set()
            if not release.wait(5):
                raise TimeoutError("synthetic queue timeout")
        async def submit(operation):
            nonlocal calls
            calls += 1
            if calls == phase:
                futures.append(writer.submit_future(blocker))
                if not await asyncio.to_thread(started.wait, 2):
                    raise TimeoutError("synthetic worker did not start")
                futures.append(writer.submit_future(lambda _connection: None))
                if pause_during:
                    app.state.capture_latch.pause()
            return await original(operation)
        try:
            with patch.object(writer, "submit_rejectable", side_effect=submit):
                response = self.post(device, [event])
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"error": "ingest_overloaded"})
            self.assertEqual(response.headers["retry-after"], "1")
            self.assertEqual(app.state.capture_latch.is_paused(), pause_during)
            with closing(sqlite3.connect(writer.path)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
        finally:
            release.set()
            try:
                for future in futures:
                    future.result(timeout=5)
            finally:
                writer.queue.maxsize = original_capacity
        if pause_after or pause_during:
            if pause_after:
                app.state.capture_latch.pause()
            self.assertEqual(self.post(device, [event]).status_code, 403)
        else:
            accepted = self.post(device, [event])
            self.assertEqual(accepted.status_code, 200, f"Unexpected accepted response status: {accepted.status_code}")
            self.assertEqual(accepted.json()["results"], ["accepted"])
            duplicate = self.post(device, [event])
            self.assertEqual(duplicate.status_code, 200, f"Unexpected duplicate response status: {duplicate.status_code}")
            self.assertEqual(duplicate.json()["results"], ["duplicate"])

    def test_overload_before_authorization(self):
        self.exercise(1)
    def test_overload_before_policy(self):
        self.exercise(2)
    def test_overload_before_journal_check(self):
        self.exercise(3)

    def test_overload_before_classification(self):
        self.exercise(4)
    def test_overload_before_commit(self):
        self.exercise(5)
    def test_later_pause_blocks_retry(self):
        self.exercise(5, pause_after=True)

    def test_concurrent_pause_is_never_undone(self):
        self.exercise(5, pause_during=True)

    def test_classifier_cannot_impersonate_overload(self):
        self.exercise(0, classifier_failure=True)
