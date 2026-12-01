"""Owner receives a bounded snapshot of automatic retention scheduling."""

import time
import unittest
from functools import partial
from unittest.mock import patch

import test_sources_http as fixture

PATH = "/api/v1/privacy/retention/status"


class RetentionStatusHttpTests(unittest.TestCase):
    setUp = fixture.SourcesHttpTests.setUp
    tearDown = fixture.SourcesHttpTests.tearDown

    def write(self, callback):
        return self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit, callback))

    def test_owner_snapshot_and_running_job_deferral(self):
        result = self.client.get(PATH)
        self.assertEqual((result.status_code, result.json()), (200, {"state": "unconfigured"}))
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.write(lambda db: db.execute("INSERT INTO app_metadata(key,value) VALUES (?,?)",
                                        ("deletion:journal_generation", "a" * 32)))
        self.assertEqual(self.client.get(PATH).json(), {"state": "scheduled"})
        self.write(lambda db: db.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,?)",
                                        ("synthetic-job", "fixture.v1", "running")))
        result = self.client.get(PATH)
        self.assertEqual(result.json(), {"state": "deferred"})
        self.assertNotIn("synthetic-job", result.text)
        self.write(lambda db: db.execute("DELETE FROM jobs"))
        self.assertEqual(self.client.get(PATH).json(), {"state": "scheduled"})

    def test_rejects_unauthorized_query_bad_binding_and_stopped_scheduler(self):
        self.assertEqual(self.client.get(PATH + "?extra=1").status_code, 400)
        scheduler = self.client.app.state.scheduler
        with patch.object(scheduler, "maintenance", None):
            self.assertEqual(self.client.get(PATH).status_code, 503)
        self.write(lambda db: db.execute("INSERT INTO app_metadata(key,value) VALUES (?,?)",
                                        ("deletion:journal_generation", "bad")))
        self.assertEqual(self.client.get(PATH).status_code, 503)
        self.client.cookies.clear()
        self.assertEqual(self.client.get(PATH).status_code, 401)

    def test_status_authorizer_blocks_triggered_job_writes(self):
        self.write(lambda db: db.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,?)",
                                        ("synthetic-job", "fixture.v1", "pending")))
        self.write(lambda db: db.execute("CREATE TRIGGER synthetic_status_trigger AFTER UPDATE ON owner_sessions "
                                        "BEGIN DELETE FROM jobs; END"))
        with patch("personalcontext.ingest.deletion.retention_status._now", return_value=int(time.time()) + 2):
            self.assertEqual(self.client.get(PATH).status_code, 503)
        count = self.write(lambda db: db.execute("SELECT count(*) FROM jobs").fetchone()[0])
        self.assertEqual(count, 1)
