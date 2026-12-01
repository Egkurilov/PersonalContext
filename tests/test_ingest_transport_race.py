"""Pause and resume must not revive a previously received synthetic batch."""

import sqlite3
import sys
import time
import unittest
from contextlib import closing
from datetime import UTC, datetime
from functools import partial
from unittest.mock import patch

import test_ingest_transport_enabled as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.devices.pairing import revoke_device
from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch
from personalcontext.privacy.policy_store import PolicyDraft, save_policy


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestTransportRaceTests(unittest.TestCase):
    setUp = fixture.IngestTransportEnabledTests.setUp
    tearDown = fixture.IngestTransportEnabledTests.tearDown
    create = fixture.IngestTransportEnabledTests.create
    enable_synthetic = fixture.IngestTransportEnabledTests.enable_synthetic
    post = fixture.IngestTransportEnabledTests.post

    def prepare_event(self):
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
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event.update(started_at=now, observed_at=now)
        return device, source, event

    def assert_empty(self):
        with closing(sqlite3.connect(self.client.app.state.scheduler.writer.path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)

    def test_pause_and_resume_before_writer_cannot_revive_batch(self):
        device, _source, event = self.prepare_event()
        latch = self.client.app.state.capture_latch

        async def interleave(*args, **kwargs):
            latch.pause()
            self.assertTrue(latch.drain())
            self.assertTrue(latch.resume_if_unchanged(latch.generation()))
            return await submit_journal_guarded_batch(*args, **kwargs)

        with patch("personalcontext.ingest.transport.http.submit_journal_guarded_batch", side_effect=interleave):
            response = self.post(device, [event])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"], ["rejected"])
        self.assert_empty()

    def test_revocation_before_writer_blocks_batch(self):
        device, _source, event = self.prepare_event()
        app = self.client.app
        async def interleave(*args, **kwargs):
            result = await app.state.scheduler.writer.submit(partial(revoke_device,
                token=self.client.cookies.get("pc_session"), csrf=self.owner_headers["X-CSRF-Token"],
                device_id=device["device_id"], now=int(time.time())))
            self.assertTrue(result)
            return await submit_journal_guarded_batch(*args, **kwargs)
        with patch("personalcontext.ingest.transport.http.submit_journal_guarded_batch", side_effect=interleave):
            response = self.post(device, [event])
        self.assertEqual(response.json()["results"], ["rejected"])
        self.assert_empty()

    def test_new_deny_before_writer_blocks_batch(self):
        device, source, event = self.prepare_event()
        app = self.client.app
        draft = PolicyDraft(False, 600, frozenset({source}), frozenset({source}), frozenset({(source, "metadata")}))
        async def interleave(*args, **kwargs):
            result = await app.state.scheduler.writer.submit(partial(save_policy,
                token=self.client.cookies.get("pc_session"), csrf=self.owner_headers["X-CSRF-Token"],
                expected_version=3, draft=draft, now=int(time.time())))
            self.assertEqual(result.status, "ok")
            return await submit_journal_guarded_batch(*args, **kwargs)
        with patch("personalcontext.ingest.transport.http.submit_journal_guarded_batch", side_effect=interleave):
            response = self.post(device, [event])
        self.assertEqual(response.json()["results"], ["rejected"])
        self.assert_empty()
