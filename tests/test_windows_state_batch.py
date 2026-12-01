"""Synthetic Windows idle and lock events use the consent-guarded ledger."""

import json
import unittest
import uuid
from datetime import UTC, datetime
from functools import partial

import test_device_capture_guard as fixture
from test_windows_active import windows_event

from personalcontext.devices.pairing import revoke_device
from personalcontext.ingest.visit.batch import submit_visit_batch
from personalcontext.privacy.policy_store import PolicyDraft, save_policy
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.sources.registry import create_source, set_source_pause


class WindowsStateBatchTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.DeviceCaptureGuardTests.asyncSetUp
    asyncTearDown = fixture.DeviceCaptureGuardTests.asyncTearDown

    async def test_consent_validation_duplicate_and_no_payload(self):
        device = self.devices[0]
        source = await self.writer.submit(partial(create_source, token=self.owner.token, csrf=self.owner.csrf,
            device_id=device.device_id, kind="windows", now=1010))
        event = windows_event(device.device_id, source.source_id) | {"kind": "idle", "payload": {}, "policy_version": 2}
        context = SanitizerContext(private=False, sensitivity="ordinary")

        async def send(values, ctx=context):
            return await submit_visit_batch(self.writer, self.latch, device.token, device.device_id,
                json.dumps(values).encode(), ctx, clock=lambda: datetime.fromtimestamp(1016, UTC))

        self.assertEqual(await send([event]), ["rejected"])
        grant = PolicyDraft(False, 600, frozenset({source.source_id}), frozenset(),
                            frozenset({(source.source_id, "metadata")}))
        await self.writer.submit(partial(save_policy, token=self.owner.token, csrf=self.owner.csrf,
                                         expected_version=1, draft=grant, now=1012))
        await self.writer.submit(partial(set_source_pause, token=self.owner.token, csrf=self.owner.csrf,
                                         source_id=source.source_id, expected_revision=1, paused=False, now=1014))
        lock = event | {"kind": "lock", "event_id": str(uuid.uuid4()), "source_event_key": "synthetic-lock"}
        invalid = event | {"event_id": str(uuid.uuid4()), "source_event_key": "bad", "payload": {"title": "synthetic"}}
        self.assertEqual(await send([event, lock, invalid, event | {"duration_ms": 999}]),
                         ["accepted", "accepted", "rejected", "rejected"])
        self.assertEqual(await send([event, lock]), ["duplicate", "duplicate"])
        self.assertEqual(await send([event], SanitizerContext(private=True, sensitivity="ordinary")), ["rejected"])
        self.assertEqual(await send([event], SanitizerContext(private=False, sensitivity="unknown")), ["rejected"])
        wrong_source = event | {"event_id": str(uuid.uuid4()), "source_event_key": "wrong-source", "source_id": self.source}
        self.assertEqual(await send([wrong_source]), ["rejected"])
        wrong_device = event | {"device_id": self.devices[1].device_id}
        self.assertEqual(await send([wrong_device]), ["rejected"])
        rows = await self.writer.submit(lambda c: c.execute("SELECT kind,payload_json FROM events ORDER BY kind").fetchall())
        self.assertEqual(rows, [("idle", "{}"), ("lock", "{}")])
        self.assertEqual(await self.writer.submit(lambda c: c.execute("SELECT count(*) FROM jobs").fetchone()[0]), 2)
        await self.writer.submit(partial(revoke_device, token=self.owner.token, csrf=self.owner.csrf,
                                         device_id=device.device_id, now=1016))
        self.assertEqual(await send([event]), ["rejected"])
