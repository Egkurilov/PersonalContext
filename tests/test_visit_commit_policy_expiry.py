"""Policy expiry during final ledger checks must roll back the batch."""

import json
import unittest
from datetime import UTC, datetime
from unittest.mock import patch

import test_web_visit_guards as fixture
from test_web_active import active_event
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.active import service as active_service
from personalcontext.ingest.visit import batch, service
from personalcontext.privacy.sanitizer.rules import SanitizerContext


class BatchCommitPolicyExpiryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    counts = fixture.WebVisitGuardTests.counts

    async def test_policy_expiring_during_final_event_check_rolls_back(self):
        await self.prepare()
        device = self.devices[0]
        event = synthetic_event(device.device_id, self.source)
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        moment = [1018]
        original = batch.matches_live

        def advance(*args):
            result = original(*args)
            moment[0] = 1613
            return result

        with patch.object(batch, "matches_live", side_effect=advance):
            result = await batch.submit_visit_batch(self.writer, self.latch, device.token, device.device_id,
                                                    json.dumps([event]).encode(), context,
                                                    clock=lambda: datetime.fromtimestamp(moment[0], UTC))
        self.assertEqual(result, ["rejected"])
        self.assertEqual(await self.counts(), (0, 0))

    async def test_policy_expiring_during_single_event_check_rolls_back(self):
        await self.prepare()
        device = self.devices[0]
        event = synthetic_event(device.device_id, self.source)
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        moment = [1018]
        original = service.matches_live

        def advance(*args):
            result = original(*args)
            moment[0] = 1613
            return result

        with patch.object(service, "matches_live", side_effect=advance):
            result = await service.submit_web_visit(self.writer, self.latch, device.token, device.device_id,
                                                    event, context, clock=lambda: datetime.fromtimestamp(moment[0], UTC))
        self.assertEqual(result, "rejected")
        self.assertEqual(await self.counts(), (0, 0))

    async def test_policy_expiring_during_active_check_rolls_back(self):
        await self.prepare()
        device = self.devices[0]
        event = active_event(device.device_id, self.source)
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        moment = [1018]
        original = active_service.matches_live

        def advance(*args):
            result = original(*args)
            moment[0] = 1613
            return result

        with patch.object(active_service, "matches_live", side_effect=advance):
            result = await active_service.submit_web_active(self.writer, self.latch, device.token, device.device_id,
                                                           event, context, clock=lambda: datetime.fromtimestamp(moment[0], UTC))
        self.assertEqual(result, "rejected")
        self.assertEqual(await self.counts(), (0, 0))
