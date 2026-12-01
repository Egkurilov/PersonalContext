"""Owner-only capacity status uses synthetic journals and events."""

import sys
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from unittest.mock import patch

import test_ingest_transport_race as fixture

from personalcontext.auth.owner_sessions import revoke_session

PATH = "/api/v1/privacy/deletion-journal/capacity"


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionCapacityStatusHttpTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    post = fixture.IngestTransportRaceTests.post
    prepare_event = fixture.IngestTransportRaceTests.prepare_event

    def test_owner_sees_unconfigured_without_creating_a_journal(self):
        response = self.client.get(PATH)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"state": "unconfigured", "remaining": None})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertFalse(self.client.app.state.deletion_root.exists())
        self.assertEqual(self.client.get(PATH + "?unexpected=1").status_code, 400)
        self.client.cookies.clear()
        self.assertEqual(self.client.get(PATH).status_code, 401)

    def test_bound_status_tracks_capacity_without_exposing_event_identifiers(self):
        device, _source, first = self.prepare_event()
        second = first | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-second"}
        with patch("personalcontext.ingest.deletion.capacity.MAX_RECORDS", 2):
            self.assertEqual(self.client.get(PATH).json(), {"state": "available", "remaining": 2})
            self.assertEqual(self.post(device, [first]).json()["results"], ["accepted"])
            self.assertEqual(self.client.get(PATH).json(), {"state": "available", "remaining": 1})
            self.assertEqual(self.post(device, [second]).json()["results"], ["accepted"])
            response = self.client.get(PATH)
        self.assertEqual(response.json(), {"state": "full", "remaining": 0})
        self.assertNotIn(first["event_id"], response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_corrupt_bound_journal_fails_closed(self):
        self.enable_synthetic()
        (self.client.app.state.deletion_root / "checkpoint.dpapi").write_bytes(b"synthetic-corrupt")
        response = self.client.get(PATH)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("synthetic-corrupt", response.text)
        self.assertTrue(self.client.app.state.capture_latch.is_paused())

    def test_unknown_table_makes_bound_capacity_unavailable(self):
        self.enable_synthetic()
        writer = self.client.app.state.scheduler.writer
        self.client.portal.call(partial(writer.submit, lambda db: db.execute("CREATE TABLE unexpected_data (value TEXT)")))
        self.assertEqual(self.client.get(PATH).status_code, 503)
        self.assertTrue(self.client.app.state.capture_latch.is_paused())

    def test_logout_after_snapshot_prevents_status_response(self):
        from personalcontext.ingest.deletion.capacity_status.snapshot import scan

        self.enable_synthetic()
        token = self.client.cookies.get("pc_session")
        scanned, release = threading.Event(), threading.Event()
        def delayed(*args, **kwargs):
            result = scan(*args, **kwargs)
            scanned.set()
            release.wait(5)
            return result
        with (patch("personalcontext.ingest.deletion.capacity_status.http.scan", side_effect=delayed),
              ThreadPoolExecutor(max_workers=1) as pool):
            response = pool.submit(self.client.get, PATH)
            try:
                self.assertTrue(scanned.wait(2))
                self.assertTrue(self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit,
                                                               partial(revoke_session, token=token))))
            finally:
                release.set()
            self.assertEqual(response.result(timeout=5).status_code, 401)

    def test_slow_snapshot_admits_only_one_reader(self):
        from personalcontext.ingest.deletion.capacity_status.snapshot import scan

        self.enable_synthetic()
        scanned, release = threading.Event(), threading.Event()
        def delayed(*args, **kwargs):
            result = scan(*args, **kwargs)
            scanned.set()
            release.wait(5)
            return result
        with (patch("personalcontext.ingest.deletion.capacity_status.http.scan", side_effect=delayed),
              ThreadPoolExecutor(max_workers=1) as pool):
            first = pool.submit(self.client.get, PATH)
            try:
                self.assertTrue(scanned.wait(2))
                self.assertEqual(self.client.get(PATH).status_code, 503)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=5).status_code, 200)
