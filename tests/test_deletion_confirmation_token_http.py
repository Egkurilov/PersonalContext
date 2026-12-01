"""Synthetic HTTP checks for preview-bound deletion capabilities."""

import sys
import unittest
import uuid
from functools import partial

import test_deletion_confirm_http as fixture
from test_sources_http import CANDIDATE, ORIGIN

from personalcontext.ingest.deletion.store import load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ConfirmationTokenHttpTests(unittest.TestCase):
    setUp = fixture.DeleteConfirmHttpTests.setUp
    tearDown = fixture.DeleteConfirmHttpTests.tearDown
    create = fixture.DeleteConfirmHttpTests.create
    enable_synthetic = fixture.DeleteConfirmHttpTests.enable_synthetic
    post = fixture.DeleteConfirmHttpTests.post
    prepare_event = fixture.DeleteConfirmHttpTests.prepare_event
    prepared = fixture.DeleteConfirmHttpTests.prepared
    preview = fixture.DeleteConfirmHttpTests.preview
    confirm = fixture.DeleteConfirmHttpTests.confirm

    def test_deletion_without_preview_token_is_rejected(self):
        event_id = self.prepared()
        body = {"event_id": event_id, "scope": "event", "counts": {"events": 1, "contents": 0, "jobs": 1}, "confirm": True}
        self.assertEqual(self.client.post(fixture.DELETE, json=body, headers=self.owner_headers).status_code, 400)
        self.assertEqual(len(load_store(self.client.app.state.deletion_root)[0]), 0)

    def test_token_cannot_be_used_for_another_event_or_replayed(self):
        device, _source, first = self.prepare_event()
        second = first | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-second"}
        self.assertEqual(self.post(device, [first, second]).json()["results"], ["accepted", "accepted"])
        preview = self.preview(first["event_id"], "event")
        self.assertEqual(self.confirm(second["event_id"], preview).status_code, 409)
        self.assertEqual(self.confirm(first["event_id"], preview).status_code, 409)
        self.assertEqual(len(load_store(self.client.app.state.deletion_root)[0]), 0)
        fresh = self.preview(first["event_id"], "event")
        self.assertEqual(self.confirm(first["event_id"], fresh).status_code, 204)
        self.assertEqual(len(load_store(self.client.app.state.deletion_root)[0]), 1)

    def test_new_session_and_changed_identity_reject_old_preview(self):
        event_id = self.prepared()
        preview = self.preview(event_id, "event")
        login = self.client.post("/api/v1/auth/login", json={"password": CANDIDATE}, headers={"Origin": ORIGIN})
        self.assertEqual(login.status_code, 200)
        self.owner_headers = {"Origin": ORIGIN, "X-CSRF-Token": login.json()["csrf"]}
        self.assertEqual(self.confirm(event_id, preview).status_code, 409)
        preview = self.preview(event_id, "event")
        self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit,
            lambda db: db.execute("UPDATE events SET source_event_key=? WHERE event_id=?", ("changed-key", event_id))))
        self.assertEqual(self.confirm(event_id, preview).status_code, 409)
        self.assertEqual(len(load_store(self.client.app.state.deletion_root)[0]), 0)
