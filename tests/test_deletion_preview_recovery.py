"""Deletion preview must not expose rows awaiting protected reconciliation."""

import hashlib
import sys
import time
import unittest
from functools import partial
from unittest.mock import patch

import test_deletion_confirm_http as fixture

from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class PreviewRecoveryTests(unittest.TestCase):
    setUp = fixture.DeleteConfirmHttpTests.setUp
    tearDown = fixture.DeleteConfirmHttpTests.tearDown
    create = fixture.DeleteConfirmHttpTests.create
    enable_synthetic = fixture.DeleteConfirmHttpTests.enable_synthetic
    post = fixture.DeleteConfirmHttpTests.post
    prepare_event = fixture.DeleteConfirmHttpTests.prepare_event
    prepared = fixture.DeleteConfirmHttpTests.prepared
    preview = fixture.DeleteConfirmHttpTests.preview
    confirm = fixture.DeleteConfirmHttpTests.confirm

    def test_marker_then_failed_reconciliation_hides_pending_row(self):
        event_id = self.prepared()
        preview = self.preview(event_id, "event")
        with patch("personalcontext.ingest.deletion.delete_one._reconcile_locked", side_effect=OSError("synthetic")):
            self.assertEqual(self.confirm(event_id, preview).status_code, 503)
        self.assertEqual(len(load_store(self.client.app.state.deletion_root)[0]), 1)
        response = self.client.post(fixture.PREVIEW, json={"event_id": event_id, "scope": "event"}, headers=self.owner_headers)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("events", response.text)
        self.assertEqual(self.confirm(event_id, preview).status_code, 503)
        self.assertEqual(len(load_store(self.client.app.state.deletion_root)[0]), 1)

    def test_recovery_begins_after_snapshot_before_http_response(self):
        event_id = self.prepared()
        writer, latch = self.client.app.state.scheduler.writer, self.client.app.state.capture_latch
        original = writer.submit_rejectable
        async def late_recovery(operation):
            result = await original(operation)
            latch.require_recovery()
            return result
        with patch.object(writer, "submit_rejectable", side_effect=late_recovery):
            response = self.client.post(fixture.PREVIEW, json={"event_id": event_id, "scope": "event"}, headers=self.owner_headers)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("events", response.text)

    def test_recovery_begins_after_confirmation_preflight(self):
        event_id = self.prepared()
        preview = self.preview(event_id, "event")
        writer, latch = self.client.app.state.scheduler.writer, self.client.app.state.capture_latch
        original = writer.submit_rejectable
        async def late_recovery(operation):
            result = await original(operation)
            latch.require_recovery()
            return result
        with patch.object(writer, "submit_rejectable", side_effect=late_recovery):
            self.assertEqual(self.confirm(event_id, preview).status_code, 503)
        self.assertEqual(len(load_store(self.client.app.state.deletion_root)[0]), 0)

    def test_normal_pause_does_not_hide_unmarked_event(self):
        event_id = self.prepared()
        self.client.app.state.capture_latch.pause()
        self.assertEqual({k: v for k, v in self.preview(event_id, "event").items() if k != "confirmation_token"},
                         {"scope": "event", "events": 1, "contents": 0, "jobs": 1})

    def test_expired_event_and_expired_content_are_unavailable(self):
        event_id = self.prepared()
        preview = self.preview(event_id, "event")
        now, body = int(time.time()), "Synthetic expired content"
        def insert(db):
            db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (event_id,))
            db.execute("INSERT INTO contents SELECT event_id,?,?,?,?,policy_version FROM events WHERE event_id=?",
                       (body, hashlib.sha256(body.encode()).digest(), now - 20, now - 10, event_id))
        writer = self.client.app.state.scheduler.writer
        self.client.portal.call(partial(writer.submit, insert))
        for scope in ("event", "content"):
            response = self.client.post(fixture.PREVIEW, json={"event_id": event_id, "scope": scope}, headers=self.owner_headers)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("contents", response.text)
        self.assertEqual(self.confirm(event_id, preview).status_code, 503)
        self.client.portal.call(partial(writer.submit, lambda db: db.execute("DELETE FROM contents WHERE event_id=?", (event_id,))))
        self.client.portal.call(partial(writer.submit, lambda db: db.execute(
            "UPDATE events SET received_at=?,expires_at=? WHERE event_id=?", (now - 20, now - 10, event_id))))
        response = self.client.post(fixture.PREVIEW, json={"event_id": event_id, "scope": "event"}, headers=self.owner_headers)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.confirm(event_id, preview).status_code, 503)

    def test_expiry_after_writer_read_prevents_response(self):
        event_id = self.prepared()
        now = int(time.time())
        writer = self.client.app.state.scheduler.writer
        self.client.portal.call(partial(writer.submit, lambda db: db.execute(
            "UPDATE events SET received_at=?,expires_at=? WHERE event_id=?", (now - 1, now + 1, event_id))))
        with patch("personalcontext.ingest.deletion.preview.snapshot._now", side_effect=[now, now, now + 1]):
            response = self.client.post(fixture.PREVIEW, json={"event_id": event_id, "scope": "event"}, headers=self.owner_headers)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("events", response.text)

    def test_expiry_after_confirmation_read_prevents_deletion(self):
        event_id = self.prepared()
        preview = self.preview(event_id, "event")
        now = int(time.time())
        writer = self.client.app.state.scheduler.writer
        self.client.portal.call(partial(writer.submit, lambda db: db.execute(
            "UPDATE events SET received_at=?,expires_at=? WHERE event_id=?", (now - 1, now + 1, event_id))))
        with patch("personalcontext.ingest.deletion.preview.snapshot._now", side_effect=[now, now, now + 1]):
            self.assertEqual(self.confirm(event_id, preview).status_code, 503)
        self.assertEqual(len(load_store(self.client.app.state.deletion_root)[0]), 0)
