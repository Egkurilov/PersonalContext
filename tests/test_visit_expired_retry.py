"""Expired ledger rows do not produce an acknowledgement or reveal conflicts."""

import json
import unittest
import uuid
from datetime import UTC, datetime

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.visit.batch import submit_visit_batch
from personalcontext.ingest.visit.service import submit_web_visit
from personalcontext.privacy.sanitizer.rules import SanitizerContext


class ExpiredRetryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    counts = fixture.WebVisitGuardTests.counts

    async def test_expired_identity_is_rejected_without_new_event_or_job(self):
        await self.prepare()
        device = self.devices[0]
        event = synthetic_event(device.device_id, self.source)
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")

        async def submit(value, timestamp):
            return await submit_web_visit(self.writer, self.latch, device.token, device.device_id, value, context,
                                          clock=lambda: datetime.fromtimestamp(timestamp, UTC))

        self.assertEqual(await submit(event, 1018), "accepted")
        await self.writer.submit(lambda connection: connection.execute("UPDATE events SET expires_at=1020"))
        self.assertEqual(await submit(event, 1019), "duplicate")
        changed = event | {"payload": event["payload"] | {"title": "Different"}}
        same_key = event | {"event_id": str(uuid.uuid4())}
        for value in (event, changed, same_key):
            self.assertEqual(await submit(value, 1020), "rejected")
        result = await submit_visit_batch(self.writer, self.latch, device.token, device.device_id,
                                          json.dumps([event]).encode(), context,
                                          clock=lambda: datetime.fromtimestamp(1020, UTC))
        self.assertEqual(result, ["rejected"])
        self.assertEqual(await self.counts(), (1, 1))
