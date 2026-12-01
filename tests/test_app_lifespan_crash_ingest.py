"""Synthetic commit survives killing an app-lifespan process before acknowledgement."""

import multiprocessing
import sqlite3
import unittest
from contextlib import closing
from functools import partial
from pathlib import Path

import test_sources_http as source_fixture
from fastapi.testclient import TestClient
from support_app_crash_worker import commit_then_wait

from personalcontext.app import create_app
from personalcontext.ingest.visit.batch import submit_visit_batch
from personalcontext.privacy.sanitizer.rules import SanitizerContext


class AppLifespanCrashIngestTests(unittest.TestCase):
    def test_committed_event_survives_process_kill_and_restart(self):
        fixture = source_fixture.SourcesHttpTests(methodName="test_device_sees_only_own_unverified_source_and_no_capture_grants")
        fixture.setUp()
        closed = False
        process = None
        parent = child = None
        try:
            device = fixture.devices[0]
            source = fixture.create(device).json()["source_id"]
            filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [],
                       "allowed_apps": [], "denied_apps": []}
            self.assertEqual(fixture.client.patch("/api/v1/privacy/filters", headers=fixture.owner_headers,
                                                  json=filters).status_code, 200)
            self.assertEqual(fixture.client.patch(f"/api/v1/sources/{source}", headers=fixture.owner_headers,
                                                  json={"revision": 1, "paused": False}).status_code, 200)
            policy = {"version": 2, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                      "grants": [{"source": source, "scope": "metadata"}]}
            self.assertEqual(fixture.client.patch("/api/v1/privacy/policy", headers=fixture.owner_headers,
                                                  json=policy).status_code, 200)
            path = Path(fixture.directory.name) / "context.db"
            fixture.client.__exit__(None, None, None)
            closed = True
            parent, child = multiprocessing.get_context("spawn").Pipe()
            process = multiprocessing.get_context("spawn").Process(target=commit_then_wait,
                                                                     args=(str(path), child, device, source))
            process.start()
            child.close()
            self.assertTrue(parent.poll(30), "Synthetic app did not reach commit")
            marker, raw = parent.recv()
            self.assertEqual(marker, "committed")
            process.kill()
            process.join(10)
            self.assertFalse(process.is_alive())
            self.assertNotEqual(process.exitcode, 0)
            self._verify_restart(path, device, source, raw)
        finally:
            if process is not None and process.is_alive():
                process.kill()
                process.join(10)
            if parent is not None:
                parent.close()
            if child is not None:
                child.close()
            if not closed:
                fixture.client.__exit__(None, None, None)
            fixture.directory.cleanup()

    def _verify_restart(self, path, device, source, raw):
        app = create_app(path)
        with TestClient(app, base_url=source_fixture.ORIGIN, client=("127.0.0.1", 1000)) as client:
            origin = {"Origin": source_fixture.ORIGIN}
            login = client.post("/api/v1/auth/login", json={"password": source_fixture.CANDIDATE}, headers=origin)
            self.assertEqual(login.status_code, 200)
            owner = {**origin, "X-CSRF-Token": login.json()["csrf"]}
            self.assertTrue(app.state.capture_latch.is_paused())
            policy = {"version": 4, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                      "grants": [{"source": source, "scope": "metadata"}]}
            response = client.patch("/api/v1/privacy/policy", headers=owner, json=policy)
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.json()["local_paused"])
            context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
            result = client.portal.call(partial(submit_visit_batch, app.state.scheduler.writer, app.state.capture_latch,
                                                device["token"], device["device_id"], raw, context))
            self.assertEqual(result, ["duplicate"])
            with closing(sqlite3.connect(path)) as connection:
                counts = (connection.execute("SELECT count(*) FROM events").fetchone()[0],
                          connection.execute("SELECT count(*) FROM jobs").fetchone()[0])
            self.assertEqual(counts, (1, 1))
