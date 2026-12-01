"""Synthetic markers and damaged journals must not reveal stale counts."""

import hashlib
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from unittest.mock import patch

import test_deletion_confirm_http as fixture

from personalcontext.ingest.deletion.content_store import append_content_identity
from personalcontext.ingest.deletion.store import append_identity, load_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class PreviewJournalTests(unittest.TestCase):
    setUp = fixture.DeleteConfirmHttpTests.setUp
    tearDown = fixture.DeleteConfirmHttpTests.tearDown
    create = fixture.DeleteConfirmHttpTests.create
    enable_synthetic = fixture.DeleteConfirmHttpTests.enable_synthetic
    post = fixture.DeleteConfirmHttpTests.post
    prepare_event = fixture.DeleteConfirmHttpTests.prepare_event
    preview = fixture.DeleteConfirmHttpTests.preview
    confirm = fixture.DeleteConfirmHttpTests.confirm

    def event(self):
        device, _source, event = self.prepare_event()
        self.assertEqual(self.post(device, [event]).json()["results"], ["accepted"])
        return event

    def unavailable(self, event_id, preview):
        result = self.client.post(fixture.PREVIEW, json={"event_id": event_id, "scope": "event"}, headers=self.owner_headers)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("events", result.text)
        self.assertEqual(self.confirm(event_id, preview).status_code, 503)

    def test_external_full_marker_hides_unreconciled_row(self):
        event = self.event()
        preview = self.preview(event["event_id"], "event")
        append_identity(self.client.app.state.deletion_root, event["event_id"], event["source_id"], event["source_event_key"])
        self.assertFalse(self.client.app.state.capture_latch.is_paused())
        self.unavailable(event["event_id"], preview)
        self.assertTrue(self.client.app.state.capture_latch.is_paused())

    def test_external_content_marker_hides_unreconciled_content(self):
        event, body = self.event(), "Synthetic content"
        event_id = event["event_id"]
        def insert(db):
            db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (event_id,))
            db.execute("INSERT INTO contents SELECT event_id,?,?,received_at,received_at+1000,policy_version "
                       "FROM events WHERE event_id=?", (body, hashlib.sha256(body.encode()).digest(), event_id))
        self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit, insert))
        preview, root = self.preview(event_id, "event"), self.client.app.state.deletion_root
        generation = load_store(root)[1].generation.hex()
        append_content_identity(root, event_id, event["source_id"], event["source_event_key"], expected_generation=generation)
        self.unavailable(event_id, preview)

    def test_corrupt_bound_journal_never_returns_counts(self):
        event = self.event()
        preview, root = self.preview(event["event_id"], "event"), self.client.app.state.deletion_root
        (root / "checkpoint.dpapi").write_bytes(b"synthetic-corrupt")
        self.unavailable(event["event_id"], preview)

    def test_logout_during_scan_denies_result_and_scan_does_not_hold_writer(self):
        from personalcontext.auth.owner_sessions import revoke_session
        from personalcontext.ingest.deletion.preview.journal import _scan

        event = self.event()
        token = self.client.cookies.get("pc_session")
        started, release = threading.Event(), threading.Event()
        def delayed(*args):
            _scan(*args)
            started.set()
            release.wait(5)
        with (patch("personalcontext.ingest.deletion.preview.journal._scan", side_effect=delayed),
              ThreadPoolExecutor(max_workers=1) as pool):
            future = pool.submit(self.client.post, fixture.PREVIEW,
                                 json={"event_id": event["event_id"], "scope": "event"}, headers=self.owner_headers)
            try:
                self.assertTrue(started.wait(2))
                other = self.client.post(fixture.PREVIEW, json={"event_id": event["event_id"], "scope": "event"},
                                         headers=self.owner_headers)
                self.assertEqual(other.status_code, 503)
                self.assertTrue(self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit,
                                                               partial(revoke_session, token=token))))
            finally:
                release.set()
            self.assertEqual(future.result(timeout=5).status_code, 403)

    def test_content_added_during_scan_invalidates_snapshot(self):
        from personalcontext.ingest.deletion.preview.journal import _scan

        event, body = self.event(), "Synthetic late content"
        event_id, started, release = event["event_id"], threading.Event(), threading.Event()
        def delayed(*args):
            _scan(*args)
            started.set()
            release.wait(5)
        def insert(db):
            db.execute("UPDATE events SET consent_scope='text' WHERE event_id=?", (event_id,))
            db.execute("INSERT INTO contents SELECT event_id,?,?,received_at,received_at+1000,policy_version "
                       "FROM events WHERE event_id=?", (body, hashlib.sha256(body.encode()).digest(), event_id))
        with (patch("personalcontext.ingest.deletion.preview.journal._scan", side_effect=delayed),
              ThreadPoolExecutor(max_workers=1) as pool):
            future = pool.submit(self.client.post, fixture.PREVIEW,
                                 json={"event_id": event_id, "scope": "event"}, headers=self.owner_headers)
            try:
                self.assertTrue(started.wait(2))
                self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit, insert))
            finally:
                release.set()
            response = future.result(timeout=5)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("contents", response.text)
