"""An HTTP response withheld after commit survives a synthetic process kill."""

import multiprocessing
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path

import test_ingest_transport_race as fixture
from fastapi.testclient import TestClient
from support_http_ingest_crash import http_commit_then_wait
from test_sources_http import CANDIDATE, ORIGIN

from personalcontext.app import create_app
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestHttpCrashTests(unittest.TestCase):
    def test_committed_http_batch_retries_as_duplicate_after_process_kill(self):
        sample = fixture.IngestTransportRaceTests(methodName="test_pause_and_resume_before_writer_cannot_revive_batch")
        sample.setUp()
        process = parent = child = None
        closed = False
        try:
            device, source, _event = sample.prepare_event()
            path, root = Path(sample.directory.name) / "context.db", sample.client.app.state.deletion_root
            sample.client.__exit__(None, None, None)
            closed = True
            parent, child = multiprocessing.get_context("spawn").Pipe()
            process = multiprocessing.get_context("spawn").Process(target=http_commit_then_wait,
                args=(str(path), str(root), child, device, source))
            process.start()
            child.close()
            self.assertTrue(parent.poll(30), "Synthetic app did not reach commit")
            marker, event = parent.recv()
            self.assertEqual(marker, "committed")
            process.kill()
            process.join(10)
            self.assertFalse(process.is_alive())
            self.assertNotEqual(process.exitcode, 0)
            self.verify_restart(path, root, device, source, event)
        finally:
            if process is not None and process.is_alive():
                process.kill()
                process.join(10)
            if parent is not None:
                parent.close()
            if child is not None:
                child.close()
            if not closed:
                sample.client.__exit__(None, None, None)
            sample.directory.cleanup()
            if hasattr(sample, "journal_directory"):
                sample.journal_directory.cleanup()

    def verify_restart(self, path, root, device, source, event):
        app = create_app(path, deletion_root=root)
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        app.state.ingest_classifier = lambda _device, _origin, _body: context
        with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
            origin = {"Origin": ORIGIN}
            login = client.post("/api/v1/auth/login", json={"password": CANDIDATE}, headers=origin)
            owner = {**origin, "X-CSRF-Token": login.json()["csrf"]}
            self.assertTrue(app.state.capture_latch.is_paused())
            policy = {"version": 4, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                      "grants": [{"source": source, "scope": "metadata"}]}
            self.assertEqual(client.patch("/api/v1/privacy/policy", headers=owner, json=policy).status_code, 200)
            response = client.post("/api/v1/ingest/batch", json=[event], headers={
                "Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"]})
            self.assertEqual(response.json()["results"], ["duplicate"])
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
