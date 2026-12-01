"""Old-version retries may acknowledge durable records only under current consent."""

import json
import unittest
import uuid
from datetime import UTC, datetime
from functools import partial

import test_web_visit_guards as fixture
from test_web_active import active_event
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.active.service import submit_web_active
from personalcontext.ingest.visit.batch import submit_visit_batch
from personalcontext.ingest.visit.service import submit_web_visit
from personalcontext.privacy.policy_store import PolicyDraft, save_policy
from personalcontext.privacy.sanitizer.rules import SanitizerContext


class VisitPolicyRetryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    counts = fixture.WebVisitGuardTests.counts

    async def test_only_identical_committed_old_version_retries_with_current_consent(self):
        await self.prepare()
        device = self.devices[0]
        event = synthetic_event(device.device_id, self.source)
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")

        async def one(value, token=device.token):
            return await submit_web_visit(self.writer, self.latch, token, device.device_id, value, context,
                                          clock=lambda: datetime.fromtimestamp(1018, UTC))

        self.assertEqual(await one(event), "accepted")
        grant = PolicyDraft(False, 600, frozenset({self.source}), frozenset(), frozenset({(self.source, "metadata")}))
        await self.writer.submit(partial(save_policy, token=self.owner.token, csrf=self.owner.csrf,
                                         expected_version=3, draft=grant, now=1017))
        missing = event | {"event_id": str(uuid.uuid4()), "source_event_key": "not-committed"}
        changed = event | {"payload": event["payload"] | {"title": "Different"}}
        self.assertEqual(await one(event), "duplicate")
        self.assertEqual(await one(event, self.devices[1].token), "rejected")
        self.assertEqual(await one(missing), "rejected")
        self.assertEqual(await one(changed), "rejected")
        self.assertEqual(await one(event | {"policy_version": 5}), "rejected")
        results = await submit_visit_batch(self.writer, self.latch, device.token, device.device_id,
                                           json.dumps([event, missing]).encode(), context,
                                           clock=lambda: datetime.fromtimestamp(1018, UTC))
        self.assertEqual(results, ["duplicate", "rejected"])
        deny = PolicyDraft(False, 600, frozenset({self.source}), frozenset({self.source}), grant.grants)
        await self.writer.submit(partial(save_policy, token=self.owner.token, csrf=self.owner.csrf,
                                         expected_version=4, draft=deny, now=1018))
        self.assertEqual(await one(event), "rejected")
        self.assertEqual(await self.counts(), (1, 1))

    async def test_active_interval_retry_after_policy_update(self):
        await self.prepare()
        device = self.devices[0]
        event = active_event(device.device_id, self.source)
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")

        async def send(value):
            return await submit_web_active(self.writer, self.latch, device.token, device.device_id, value, context,
                                           clock=lambda: datetime.fromtimestamp(1018, UTC))

        self.assertEqual(await send(event), "accepted")
        grant = PolicyDraft(False, 600, frozenset({self.source}), frozenset(), frozenset({(self.source, "metadata")}))
        await self.writer.submit(partial(save_policy, token=self.owner.token, csrf=self.owner.csrf,
                                         expected_version=3, draft=grant, now=1017))
        self.assertEqual(await send(event), "duplicate")
        self.assertEqual(await send(event | {"event_id": str(uuid.uuid4()), "source_event_key": "new-event"}), "rejected")
        self.assertEqual(await self.counts(), (1, 1))
