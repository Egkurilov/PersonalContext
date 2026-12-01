"""Expired ledger rows do not produce an acknowledgement or reveal conflicts."""

import json
import unittest
import uuid
from datetime import UTC, datetime
from unittest.mock import patch

import test_web_visit_guards as fixture
from test_web_active import active_event
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.active import service as active_service
from personalcontext.ingest.visit import batch, service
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

    async def test_active_retry_is_rechecked_before_commit(self):
        await self.prepare()
        device = self.devices[0]
        event = active_event(device.device_id, self.source)
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        moment = [1018]
        clock = lambda: datetime.fromtimestamp(moment[0], UTC)
        args = (self.writer, self.latch, device.token, device.device_id, event, context)
        self.assertEqual(await active_service.submit_web_active(*args, clock=clock), "accepted")
        await self.writer.submit(lambda connection: connection.execute("UPDATE events SET expires_at=1020"))
        original = active_service._record_browser

        def advance(*args):
            result = original(*args)
            moment[0] = 1020
            return result

        moment[0] = 1019
        with patch.object(active_service, "_record_browser", side_effect=advance):
            self.assertEqual(await active_service.submit_web_active(*args, clock=clock), "rejected")
        self.assertEqual(await self.counts(), (1, 1))

    async def test_expiry_before_commit_rolls_back_single_and_batch(self):
        await self.prepare()
        device = self.devices[0]
        event = synthetic_event(device.device_id, self.source)
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        moment = [1018]
        clock = lambda: datetime.fromtimestamp(moment[0], UTC)
        args = (self.writer, self.latch, device.token, device.device_id)
        self.assertEqual(await submit_web_visit(*args, event, context, clock=clock), "accepted")
        await self.writer.submit(lambda connection: connection.execute("UPDATE events SET expires_at=1020"))
        original = service._record_browser

        def advance_after_single(*args):
            result = original(*args)
            moment[0] = 1020
            return result

        moment[0] = 1019
        with patch.object(service, "_record_browser", side_effect=advance_after_single):
            self.assertEqual(await submit_web_visit(*args, event, context, clock=clock), "rejected")
        fresh = event | {"event_id": str(uuid.uuid4()), "source_event_key": "second"}
        original_batch = batch._record

        def advance_after_retry(connection, value, *args):
            result = original_batch(connection, value, *args)
            if value.event_id == event["event_id"]:
                moment[0] = 1020
            return result

        moment[0] = 1019
        with patch.object(batch, "_record", side_effect=advance_after_retry):
            self.assertEqual(await submit_visit_batch(*args, json.dumps([fresh, event]).encode(), context,
                                                       clock=clock), ["rejected", "rejected"])
        self.assertEqual(await self.counts(), (1, 1))
