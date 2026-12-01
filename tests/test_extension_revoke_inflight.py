"""Synthetic self-revocation between ingest authorization and final commit."""

import asyncio
import sqlite3
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from unittest.mock import patch

import test_ingest_transport_enabled as fixture
from test_web_visit_ledger import synthetic_event

import personalcontext.ingest.transport.http as ingest_http

ORIGIN = "chrome-extension://" + "a" * 32


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ExtensionRevokeInflightTests(unittest.TestCase):
    setUp = fixture.IngestTransportEnabledTests.setUp
    tearDown = fixture.IngestTransportEnabledTests.tearDown
    create = fixture.IngestTransportEnabledTests.create
    enable_synthetic = fixture.IngestTransportEnabledTests.enable_synthetic

    def test_self_revoke_before_final_commit_prevents_ingestion(self):
        self.enable_synthetic()
        issued = self.client.post("/api/v1/devices/pairing-codes/extension", headers=self.owner_headers,
                                  json={"scopes": "ingest", "origin": ORIGIN})
        device = self.client.post("/api/v1/devices/enroll", headers={"Origin": ORIGIN},
                                  json={"code": issued.json()["code"]}).json()
        source = self.create(device).json()["source_id"]
        filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [], "allowed_apps": [], "denied_apps": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/filters", json=filters, headers=self.owner_headers).status_code, 200)
        self.assertEqual(self.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False},
                                           headers=self.owner_headers).status_code, 200)
        policy = {"version": 2, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                  "grants": [{"source": source, "scope": "metadata"}]}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=policy, headers=self.owner_headers).status_code, 200)
        stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event = synthetic_event(device["device_id"], source) | {"started_at": stamp, "observed_at": stamp}
        headers = {"Origin": ORIGIN, "Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"]}
        entered, release = threading.Event(), threading.Event()
        original = ingest_http.submit_journal_guarded_batch

        async def hold(*args, **kwargs):
            entered.set()
            if not await asyncio.to_thread(release.wait, 10):
                raise TimeoutError("Synthetic ingest barrier timed out")
            return await original(*args, **kwargs)

        with patch.object(ingest_http, "submit_journal_guarded_batch", side_effect=hold), ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.client.post, "/api/v1/ingest/batch", json=[event], headers=headers)
            try:
                self.assertTrue(entered.wait(5), "Synthetic request did not reach commit barrier")
                revoked = self.client.post("/api/v1/device/revoke", json={"device_id": device["device_id"]}, headers=headers)
                self.assertEqual(revoked.status_code, 204)
            finally:
                release.set()
            result = pending.result(timeout=10)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json(), {"results": ["rejected"], "codes": ["not_committed"]})
        with closing(sqlite3.connect(self.client.app.state.scheduler.writer.path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
