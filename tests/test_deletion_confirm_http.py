"""Owner-confirmed deletion uses only synthetic journal and event fixtures."""

import hashlib
import sys
import unittest
import uuid
from functools import partial
from unittest.mock import patch

import test_ingest_transport_race as fixture

from personalcontext.ingest.deletion.store import load_store

PREVIEW = "/api/v1/privacy/deletion-preview"
DELETE = "/api/v1/privacy/delete-event"


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeleteConfirmHttpTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    post = fixture.IngestTransportRaceTests.post
    prepare_event = fixture.IngestTransportRaceTests.prepare_event

    def prepared(self):
        device, _source, event = self.prepare_event()
        self.assertEqual(self.post(device, [event]).json()["results"], ["accepted"])
        return event["event_id"]

    def preview(self, event_id, scope):
        response = self.client.post(PREVIEW, json={"event_id": event_id, "scope": scope}, headers=self.owner_headers)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def confirm(self, event_id, preview, *, headers=None, confirmation=True):
        return self.client.post(DELETE, json={"event_id": event_id, "scope": preview["scope"],
            "counts": {key: preview[key] for key in ("events", "contents", "jobs")}, "confirm": confirmation,
            "confirmation_token": preview["confirmation_token"]},
            headers=self.owner_headers if headers is None else headers)

    def test_owner_event_deletion_records_marker_and_pauses(self):
        event_id = self.prepared()
        result = self.confirm(event_id, self.preview(event_id, "event"))
        self.assertEqual(result.status_code, 204)
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertTrue(self.client.app.state.capture_latch.is_paused())
        self.assertEqual(self.preview(event_id, "event"), {"scope": "event", "events": 0, "contents": 0, "jobs": 0, "confirmation_token": None})
        self.assertEqual(len(load_store(self.client.app.state.deletion_root)[0]), 1)
        self.assertEqual(self.client.get("/readyz").status_code, 200)
        audit = self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit, lambda db: db.execute(
            "SELECT event_type,actor,status FROM security_audit WHERE event_type='event_delete'").fetchall()))
        self.assertEqual(audit, [("event_delete", "owner", "success")])

    def test_owner_content_deletion_preserves_event_and_job(self):
        event_id, body = self.prepared(), "Synthetic content"
        def insert(db):
            db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (event_id,))
            db.execute("INSERT INTO contents SELECT event_id,?,?,received_at,received_at+1000,policy_version "
                       "FROM events WHERE event_id=?", (body, hashlib.sha256(body.encode()).digest(), event_id))
        self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit, insert))
        self.assertEqual(self.confirm(event_id, self.preview(event_id, "content")).status_code, 204)
        self.assertEqual({k: v for k, v in self.preview(event_id, "event").items() if k != "confirmation_token"},
                         {"scope": "event", "events": 1, "contents": 0, "jobs": 1})
        self.assertEqual(len(load_store(self.client.app.state.deletion_root)[0]), 1)

    def test_stale_confirmation_missing_csrf_and_absent_target_do_not_pause(self):
        event_id = self.prepared()
        preview = self.preview(event_id, "event")
        self.assertEqual(self.confirm(event_id, preview, confirmation=False).status_code, 400)
        invalid = preview | {"events": True}
        self.assertEqual(self.confirm(event_id, invalid).status_code, 400)
        self.assertEqual(self.confirm(event_id, preview, headers={"Origin": "http://127.0.0.1:17890"}).status_code, 403)
        stale = preview | {"contents": 1}
        self.assertEqual(self.confirm(event_id, stale).status_code, 409)
        missing = str(uuid.uuid4())
        self.assertEqual(self.confirm(missing, self.preview(missing, "event")).status_code, 400)
        self.assertFalse(self.client.app.state.capture_latch.is_paused())
        self.assertEqual(len(load_store(self.client.app.state.deletion_root)[0]), 0)
        self.assertEqual({k: v for k, v in self.preview(event_id, "event").items() if k != "confirmation_token"},
                         {k: v for k, v in preview.items() if k != "confirmation_token"})

    def test_content_added_after_preview_blocks_marker(self):
        from personalcontext.ingest.deletion.quiesced import delete_quiesced

        event_id = self.prepared()
        preview = self.preview(event_id, "event")
        body = "Synthetic late content"
        async def change_then_delete(scheduler, latch, **kwargs):
            def insert(db):
                db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (event_id,))
                db.execute("INSERT INTO contents SELECT event_id,?,?,received_at,received_at+1000,policy_version "
                           "FROM events WHERE event_id=?", (body, hashlib.sha256(body.encode()).digest(), event_id))
            await scheduler.writer.submit(insert)
            return await delete_quiesced(scheduler, latch, **kwargs)
        with patch("personalcontext.ingest.deletion.confirm.http.delete_quiesced", side_effect=change_then_delete):
            self.assertEqual(self.confirm(event_id, preview).status_code, 503)
        self.assertEqual(len(load_store(self.client.app.state.deletion_root)[0]), 0)
        self.assertTrue(self.client.app.state.capture_latch.is_paused())
        response = self.client.post(PREVIEW, json={"event_id": event_id, "scope": "event"}, headers=self.owner_headers)
        self.assertEqual(response.status_code, 503)
        count = self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit,
            lambda db: db.execute("SELECT count(*) FROM contents WHERE event_id=?", (event_id,)).fetchone()[0]))
        self.assertEqual(count, 1)
