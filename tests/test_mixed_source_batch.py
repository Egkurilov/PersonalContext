"""Concurrent synthetic browser and Windows events share one atomic writer."""

import asyncio
import json
import time
import unittest
import uuid
from datetime import UTC, datetime
from functools import partial

import test_device_capture_guard as fixture
from test_web_visit_ledger import synthetic_event
from test_windows_active import windows_event

from personalcontext.ingest.visit.batch import submit_visit_batch
from personalcontext.privacy.filters.rules import FilterRules
from personalcontext.privacy.filters.store import save_filters
from personalcontext.privacy.policy_store import PolicyDraft, save_policy
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.sources.registry import create_source, set_source_pause


class MixedSourceBatchTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.DeviceCaptureGuardTests.asyncSetUp
    asyncTearDown = fixture.DeviceCaptureGuardTests.asyncTearDown

    async def test_hundred_mixed_events_and_concurrent_retry(self):
        device = self.devices[0]
        windows = await self.writer.submit(partial(create_source, token=self.owner.token, csrf=self.owner.csrf,
                                                    device_id=device.device_id, kind="windows", now=1010))
        rules = FilterRules(allowed_domains=frozenset({"example.org"}), allowed_apps=frozenset({"reader.exe"}))
        await self.writer.submit(partial(save_filters, token=self.owner.token, csrf=self.owner.csrf,
                                         expected=1, rules=rules, now=1011))
        sources = frozenset({self.source, windows.source_id})
        draft = PolicyDraft(False, 600, sources, frozenset(), frozenset((source, "metadata") for source in sources))
        await self.writer.submit(partial(save_policy, token=self.owner.token, csrf=self.owner.csrf,
                                         expected_version=2, draft=draft, now=1012))
        for source in sources:
            await self.writer.submit(partial(set_source_pause, token=self.owner.token, csrf=self.owner.csrf,
                                             source_id=source, expected_revision=1, paused=False, now=1014))
        browser = synthetic_event(device.device_id, self.source)
        foreground = windows_event(device.device_id, windows.source_id)
        kinds = (browser, foreground, foreground | {"kind": "idle", "payload": {}},
                 foreground | {"kind": "lock", "payload": {}})
        values = [(kinds[n % len(kinds)]) | {"event_id": str(uuid.uuid4()), "source_event_key": f"synthetic-{n}"}
                  for n in range(100)]
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), allowed_apps=frozenset({"reader.exe"}),
                                   private=False, sensitivity="ordinary")
        raw = json.dumps(values).encode()
        started = time.monotonic()

        async def send():
            return await submit_visit_batch(self.writer, self.latch, device.token, device.device_id, raw, context,
                                            clock=lambda: datetime.fromtimestamp(1016 + time.monotonic() - started, UTC))

        first, second = await asyncio.gather(send(), send())
        self.assertEqual((first + second).count("accepted"), 100)
        self.assertEqual((first + second).count("duplicate"), 100)
        counts = await self.writer.submit(lambda c: (c.execute("SELECT count(*) FROM events").fetchone()[0],
                                                     c.execute("SELECT count(*) FROM jobs").fetchone()[0]))
        self.assertEqual(counts, (100, 100))
