"""A durable deletion marker is reconciled before preview after restart."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import test_deletion_confirm_http as fixture
from fastapi.testclient import TestClient
from test_sources_http import CANDIDATE, ORIGIN

from personalcontext.app import create_app


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class PreviewRestartTests(unittest.TestCase):
    setUp = fixture.DeleteConfirmHttpTests.setUp
    tearDown = fixture.DeleteConfirmHttpTests.tearDown
    create = fixture.DeleteConfirmHttpTests.create
    enable_synthetic = fixture.DeleteConfirmHttpTests.enable_synthetic
    post = fixture.DeleteConfirmHttpTests.post
    prepare_event = fixture.DeleteConfirmHttpTests.prepare_event
    prepared = fixture.DeleteConfirmHttpTests.prepared
    preview = fixture.DeleteConfirmHttpTests.preview
    confirm = fixture.DeleteConfirmHttpTests.confirm

    def test_restart_reconciles_marker_before_preview(self):
        event_id = self.prepared()
        preview = self.preview(event_id, "event")
        with patch("personalcontext.ingest.deletion.delete_one._reconcile_locked", side_effect=OSError("synthetic")):
            self.assertEqual(self.confirm(event_id, preview).status_code, 503)
        root = self.client.app.state.deletion_root
        self.client.__exit__(None, None, None)
        app = create_app(Path(self.directory.name) / "context.db", deletion_root=root)
        self.client = TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000))
        self.client.__enter__()
        login = self.client.post("/api/v1/auth/login", json={"password": CANDIDATE}, headers={"Origin": ORIGIN})
        self.assertEqual(login.status_code, 200)
        self.owner_headers = {"Origin": ORIGIN, "X-CSRF-Token": login.json()["csrf"]}
        self.assertEqual(self.preview(event_id, "event"), {"scope": "event", "events": 0, "contents": 0, "jobs": 0, "confirmation_token": None})
        self.assertTrue(self.client.app.state.capture_latch.is_paused())
