"""Synthetic measured media intervals follow the guarded browser ledger."""

import json
import unittest
import uuid
from datetime import UTC, datetime

import test_web_visit_guards as fixture
from test_web_active import active_event

from personalcontext.ingest.visit.batch import submit_visit_batch
from personalcontext.privacy.sanitizer.rules import SanitizerContext


class MediaPlayTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    counts = fixture.WebVisitGuardTests.counts

    async def test_measured_interval_needs_permission_and_deduplicates(self):
        device = self.devices[0]
        active = active_event(device.device_id, self.source)
        event = active | {"kind": "media_play", "payload": active["payload"] | {
            "media_id": "synthetic-video", "author": "Synthetic author"}}
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")

        async def send(value, ctx=context):
            return await submit_visit_batch(self.writer, self.latch, device.token, device.device_id,
                json.dumps([value]).encode(), ctx, clock=lambda: datetime.fromtimestamp(1016, UTC))

        self.assertEqual(await send(event), ["rejected"])
        await self.prepare()
        for invalid in (event | {"duration_ms": None}, event | {"duration_ms": 0},
                        event | {"duration_ms": 999}, event | {"ended_at": None},
                        event | {"observed_at": event["started_at"]},
                        event | {"quality": "estimated"}, event | {"granularity": "point"},
                        event | {"payload": event["payload"] | {"foreground": False}},
                        event | {"payload": event["payload"] | {"media_id": "secret=synthetic"}},
                        event | {"payload": event["payload"] | {"author": "password=synthetic"}},
                        event | {"payload": event["payload"] | {"subtitle": "synthetic"}},
                        event | {"source_id": str(uuid.uuid4())}):
            self.assertEqual(await send(invalid), ["rejected"])
        self.assertEqual(await send(event, SanitizerContext(private=True, sensitivity="ordinary")), ["rejected"])
        self.assertEqual(await send(event), ["accepted"])
        self.assertEqual(await send(event), ["duplicate"])
        self.assertEqual(await self.counts(), (1, 1))
        payload = await self.writer.submit(lambda c: c.execute("SELECT payload_json FROM events").fetchone()[0])
        self.assertEqual(json.loads(payload)["media_id"], "synthetic-video")
        self.assertEqual(json.loads(payload)["author"], "Synthetic author")
        unknown = event | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-unknown",
                           "payload": event["payload"] | {"media_id": None, "author": None}}
        self.assertEqual(await send(unknown), ["accepted"])
        stored = await self.writer.submit(lambda c: c.execute(
            "SELECT payload_json FROM events WHERE event_id=?", (unknown["event_id"],)).fetchone()[0])
        self.assertIsNone(json.loads(stored)["media_id"])
        self.assertIsNone(json.loads(stored)["author"])
        self.assertEqual(await self.counts(), (2, 2))
