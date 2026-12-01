"""Owner deletion previews contain counts and an opaque token, never event data."""

import hashlib
import sys
import time
import unittest
import uuid
from functools import partial
from unittest.mock import patch

import test_ingest_transport_race as fixture

PATH = "/api/v1/privacy/deletion-preview"


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionPreviewHttpTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    post = fixture.IngestTransportRaceTests.post
    prepare_event = fixture.IngestTransportRaceTests.prepare_event

    def preview(self, event_id, scope="event", headers=None):
        return self.client.post(PATH, json={"event_id": event_id, "scope": scope},
                                headers=self.owner_headers if headers is None else headers)

    def test_scoped_counts_are_read_only(self):
        device, _source, event = self.prepare_event()
        self.assertEqual(self.post(device, [event]).json()["results"], ["accepted"])
        event_id, body = event["event_id"], "Synthetic article"
        def insert(db):
            db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (event_id,))
            db.execute("INSERT INTO contents SELECT event_id,?,?,received_at,received_at+1000,policy_version "
                       "FROM events WHERE event_id=?", (body, hashlib.sha256(body.encode()).digest(), event_id))
        self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit, insert))
        response = self.preview(event_id)
        self.assertEqual(response.status_code, 200)
        value = response.json()
        self.assertEqual({k: v for k, v in value.items() if k != "confirmation_token"},
                         {"scope": "event", "events": 1, "contents": 1, "jobs": 1})
        self.assertEqual(len(value["confirmation_token"]), 43)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertNotIn(event_id, response.text)
        self.assertNotIn(body, response.text)
        content = self.preview(event_id, "content").json()
        self.assertEqual({k: v for k, v in content.items() if k != "confirmation_token"},
                         {"scope": "content", "events": 0, "contents": 1, "jobs": 0})
        self.assertEqual(len(content["confirmation_token"]), 43)
        self.assertEqual(self.preview(str(uuid.uuid4())).json(), {"scope": "event", "events": 0, "contents": 0, "jobs": 0, "confirmation_token": None})
        self.assertFalse(self.client.app.state.capture_latch.is_paused())
        self.assertNotEqual(self.preview(event_id).json()["confirmation_token"], value["confirmation_token"])
        counts = self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit, lambda db: tuple(
            db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ("events", "contents", "jobs"))))
        self.assertEqual(counts, (1, 1, 1))

    def test_bad_origin_csrf_and_input_are_denied(self):
        event_id = str(uuid.uuid4())
        self.assertEqual(self.preview(event_id, headers={"Origin": "https://example.org"}).status_code, 403)
        self.assertEqual(self.preview(event_id, headers={"Origin": "http://127.0.0.1:17890"}).status_code, 403)
        for value in ("invalid", event_id.upper()):
            self.assertEqual(self.preview(value).status_code, 400)
        self.assertEqual(self.preview(event_id, "all").status_code, 400)
        self.assertEqual(self.client.post(PATH, json={"event_id": event_id, "scope": "event", "extra": "x"},
                                          headers=self.owner_headers).status_code, 400)
        self.client.cookies.clear()
        self.assertEqual(self.preview(event_id).status_code, 403)

    def test_clock_rollback_before_response_denies_preview(self):
        now = int(time.time())
        with patch("personalcontext.ingest.deletion.preview.snapshot._now", side_effect=[now, now - 1]):
            response = self.preview(str(uuid.uuid4()))
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("events", response.text)

    def test_unknown_schema_fails_closed(self):
        self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit,
            lambda db: db.execute("CREATE TABLE unexpected_data (value TEXT)")))
        self.assertEqual(self.preview(str(uuid.uuid4())).status_code, 503)
