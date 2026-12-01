"""Owner job counts must exclude journal-marked synthetic events."""

import sys
import time
import unittest
import uuid
from datetime import UTC, datetime
from functools import partial
from unittest.mock import patch

import test_ingest_transport_enabled as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.auth.owner_sessions import revoke_session
from personalcontext.ingest.deletion.store import append_identity
from personalcontext.jobs.status_counts import finish_snapshot


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class TombstonedJobStatusTests(unittest.TestCase):
    setUp = fixture.IngestTransportEnabledTests.setUp
    tearDown = fixture.IngestTransportEnabledTests.tearDown
    create = fixture.IngestTransportEnabledTests.create
    enable_synthetic = fixture.IngestTransportEnabledTests.enable_synthetic
    post = fixture.IngestTransportEnabledTests.post

    def test_event_and_source_markers_are_hidden_and_missing_journal_fails_closed(self):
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
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        first = synthetic_event(device["device_id"], source) | {"policy_version": 3, "started_at": now, "observed_at": now}
        second = first | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-second"}
        third = first | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-third"}
        fourth = first | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-fourth"}
        fifth = first | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-fifth"}
        expired = first | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-expired"}
        self.assertEqual(self.post(device, [first, second, third, fourth, fifth, expired]).json()["results"], ["accepted"] * 6)
        now_seconds = int(time.time())

        def setup_jobs(connection):
            for event, status in ((second, "running"), (third, "done"), (fourth, "failed")):
                connection.execute("UPDATE jobs SET status=? WHERE idempotency_key=?", (status, "event:" + event["event_id"]))
            connection.execute("UPDATE events SET received_at=?,expires_at=? WHERE event_id=?",
                               (now_seconds - 100, now_seconds - 1, expired["event_id"]))
            connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,'pending')",
                               ("synthetic-orphan", "event.normalize.v1"))

        self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit, setup_jobs))
        self.assertEqual(self.client.get("/api/v1/jobs/status").json(),
                         {"scope": "unexpired_event_normalization", "pending": 2, "running": 1, "done": 1, "failed": 1,
                          "handler_registered": False})
        root = self.client.app.state.deletion_root
        append_identity(root, first["event_id"], source, "different-source-key")
        append_identity(root, str(uuid.uuid4()), source, second["source_event_key"])
        response = self.client.get("/api/v1/jobs/status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"scope": "unexpired_event_normalization", "pending": 1,
                                           "running": 0, "done": 1, "failed": 1, "handler_registered": False})
        self.assertNotIn(first["event_id"], response.text)
        self.assertNotIn(second["source_event_key"], response.text)
        (root / "journal.bin").unlink()
        self.assertEqual(self.client.get("/api/v1/jobs/status").status_code, 503)
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/v1/jobs/status").status_code, 401)

    def test_logout_between_probe_and_journal_read_returns_no_counts(self):
        self.enable_synthetic()
        device = self.devices[0]
        source = self.create(device).json()["source_id"]
        event, now = str(uuid.uuid4()), int(time.time())

        def setup_event(connection):
            job = "event:" + event
            connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,'pending')",
                               (job, "event.normalize.v1"))
            connection.execute("INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,kind,"
                "started_at,observed_at,timezone,granularity,quality,policy_version,consent_scope,payload_json,"
                "provenance_json,received_at,expires_at,job_key) VALUES (?,?,?,'synthetic',?,'web_visit',"
                "'2026-01-01T00:00:00Z','2026-01-01T00:00:00Z','UTC','point','measured',1,'metadata','{}','{}',?,?,?)",
                (event, device["device_id"], source, b"x" * 32, now - 10, now + 300, job))

        self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit, setup_event))

        def revoke_before_read(connection, token, instant, gate, snapshot):
            self.assertTrue(revoke_session(connection, token))
            connection.commit()
            return finish_snapshot(connection, token, instant, gate, snapshot)

        with patch("personalcontext.jobs.status_writer.finish_snapshot", side_effect=revoke_before_read):
            response = self.client.get("/api/v1/jobs/status")
        self.assertEqual(response.status_code, 401)
        self.assertNotIn("pending", response.text)
