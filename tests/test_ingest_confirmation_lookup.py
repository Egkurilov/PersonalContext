"""Read-only ledger matching never inserts an absent synthetic event."""

import sqlite3
import unittest
import uuid
from contextlib import closing

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.ledger.record import record_sanitized
from personalcontext.ingest.visit.model import WebVisit
from personalcontext.privacy.capture_policy import CaptureRequest


class IngestConfirmationLookupTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def test_only_exact_live_stored_event_matches_without_writes(self):
        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        event = WebVisit.model_validate(self.event)
        request = CaptureRequest(self.source, "metadata", event.policy_version, False, "ordinary")
        payload = {"domain": "example.org", "url": "https://example.org/article", "title": "Synthetic article"}
        missing = event.model_copy(update={"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-missing"})
        conflict = payload | {"title": "Synthetic other"}
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("PRAGMA query_only=ON")
            before = connection.total_changes
            self.assertEqual(record_sanitized(connection, event, request, payload, 1014, 1016, insert=False), "duplicate")
            self.assertEqual(record_sanitized(connection, event, request, conflict, 1014, 1016, insert=False), "conflict")
            self.assertIsNone(record_sanitized(connection, missing, request, payload, 1014, 1016, insert=False))
            self.assertIsNone(record_sanitized(connection, event, request, payload, 1014, 1016 + 90 * 86400, insert=False))
            self.assertEqual(connection.total_changes, before)
            connection.rollback()
        self.assertEqual(await self.counts(), (1, 1))
