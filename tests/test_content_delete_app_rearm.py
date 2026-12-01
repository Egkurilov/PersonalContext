"""Synthetic application stays ready after protected content deletion."""

import hashlib
import sys
import unittest
from functools import partial

import test_ingest_transport_race as fixture

from personalcontext.ingest.deletion.content_quiesced import delete_content_quiesced


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ContentDeleteAppRearmTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    post = fixture.IngestTransportRaceTests.post
    prepare_event = fixture.IngestTransportRaceTests.prepare_event

    def test_application_remains_ready_with_capture_paused(self):
        device, _source, event = self.prepare_event()
        self.assertEqual(self.post(device, [event]).json()["results"], ["accepted"])
        app, body = self.client.app, "Synthetic article"
        event_id = event["event_id"]
        def insert(db):
            db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (event_id,))
            db.execute("INSERT INTO contents SELECT event_id,?,?,received_at,received_at+1000,policy_version "
                       "FROM events WHERE event_id=?", (body, hashlib.sha256(body.encode()).digest(), event_id))
        self.client.portal.call(partial(app.state.scheduler.writer.submit, insert))
        self.assertEqual(self.client.get("/readyz").status_code, 200)
        operation = partial(delete_content_quiesced, app.state.scheduler, app.state.capture_latch,
                            root=app.state.deletion_root, token=self.client.cookies.get("pc_session"),
                            csrf=self.owner_headers["X-CSRF-Token"], event_id=event_id)
        self.assertTrue(self.client.portal.call(operation))
        self.assertEqual(self.client.get("/readyz").status_code, 200)
        self.assertTrue(app.state.capture_latch.is_paused())
        self.assertEqual(self.post(device, [event]).status_code, 403)
        counts = self.client.portal.call(partial(app.state.scheduler.writer.submit, lambda db: (
            db.execute("SELECT count(*) FROM contents").fetchone()[0], db.execute("SELECT count(*) FROM events").fetchone()[0],
            db.execute("SELECT count(*) FROM jobs").fetchone()[0])))
        self.assertEqual(counts, (0, 1, 1))
