"""Synthetic Windows foreground intervals use the consent-guarded ledger."""

import json
import unittest
import uuid
from datetime import UTC, datetime
from functools import partial
from unittest.mock import patch

import test_device_capture_guard as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.devices.pairing import revoke_device
from personalcontext.ingest.visit.batch import submit_visit_batch
from personalcontext.ingest.windows.record import record_app
from personalcontext.ingest.windows.service import submit_app_active
from personalcontext.privacy.filters.rules import FilterRules
from personalcontext.privacy.filters.store import save_filters
from personalcontext.privacy.policy_store import PolicyDraft, save_policy
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.sources.registry import create_source, set_source_pause


def windows_event(device, source):
    return synthetic_event(device, source) | {
        "kind": "app_active", "granularity": "interval", "ended_at": "1970-01-01T00:16:56Z",
        "observed_at": "1970-01-01T00:16:56Z", "duration_ms": 1000,
        "payload": {"app": "Reader.EXE", "title": "Synthetic window"},
        "provenance": {"collector": "windows", "collector_version": "1.0.0", "import_id": None},
    }


class WindowsActiveTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.DeviceCaptureGuardTests.asyncSetUp
    asyncTearDown = fixture.DeviceCaptureGuardTests.asyncTearDown

    async def test_foreground_consent_sanitization_and_duplicate(self):
        device = self.devices[0]
        source = await self.writer.submit(partial(create_source, token=self.owner.token, csrf=self.owner.csrf,
                                                   device_id=device.device_id, kind="windows", now=1010))
        event = windows_event(device.device_id, source.source_id)
        context = SanitizerContext(allowed_apps=frozenset({"reader.exe"}), private=False, sensitivity="ordinary")

        async def send(value, token=device.token, classification=context):
            return await submit_app_active(self.writer, self.latch, token, device.device_id, value, classification,
                                           clock=lambda: datetime.fromtimestamp(1016, UTC))

        self.assertEqual(await send(event), "rejected")
        await self.writer.submit(partial(save_filters, token=self.owner.token, csrf=self.owner.csrf, expected=1,
                                         rules=FilterRules(allowed_apps=frozenset({"reader.exe"})), now=1011))
        grant = PolicyDraft(False, 600, frozenset({source.source_id}), frozenset(),
                            frozenset({(source.source_id, "metadata")}))
        await self.writer.submit(partial(save_policy, token=self.owner.token, csrf=self.owner.csrf,
                                         expected_version=2, draft=grant, now=1012))
        await self.writer.submit(partial(set_source_pause, token=self.owner.token, csrf=self.owner.csrf,
                                         source_id=source.source_id, expected_revision=1, paused=False, now=1014))
        self.assertEqual(await send(event, token=self.devices[1].token), "rejected")
        self.assertEqual(await send(event | {"duration_ms": 999}), "rejected")
        self.assertEqual(await send(event | {"payload": {"app": "password-manager.exe"}}), "rejected")
        self.assertEqual(await send(event | {"payload": {"app": "reader.exe", "input": "synthetic"}}), "rejected")
        self.assertEqual(await send(event, classification=SanitizerContext()), "rejected")
        def pause_after_record(*args):
            result = record_app(*args)
            self.latch.pause()
            return result

        with patch("personalcontext.ingest.windows.service.record_app", side_effect=pause_after_record):
            self.assertEqual(await send(event), "rejected")
        count = await self.writer.submit(lambda c: (c.execute("SELECT count(*) FROM events").fetchone()[0],
                                                     c.execute("SELECT count(*) FROM jobs").fetchone()[0]))
        self.assertEqual(count, (0, 0))
        self.assertTrue(self.latch.drain())
        self.assertTrue(self.latch.resume_if_unchanged(self.latch.generation()))
        self.assertEqual(await send(event), "accepted")
        self.assertEqual(await send(event), "duplicate")
        self.assertEqual(await send(event | {"event_id": str(uuid.uuid4())}), "conflict")
        old = event | {"event_id": str(uuid.uuid4()), "source_event_key": "old-app",
                       "started_at": "1970-01-01T00:16:13Z", "ended_at": "1970-01-01T00:16:14Z"}
        self.assertEqual(await send(old), "rejected")
        second = event | {"event_id": str(uuid.uuid4()), "source_event_key": "app-2"}
        results = await submit_visit_batch(self.writer, self.latch, device.token, device.device_id,
                                           json.dumps([event, second]).encode(), context,
                                           clock=lambda: datetime.fromtimestamp(1016, UTC))
        self.assertEqual(results, ["duplicate", "accepted"])
        await self.writer.submit(partial(save_policy, token=self.owner.token, csrf=self.owner.csrf,
                                         expected_version=3, draft=grant, now=1016))
        self.assertEqual(await send(event), "duplicate")
        self.assertEqual(await send(event | {"event_id": str(uuid.uuid4()), "source_event_key": "old-policy"}), "rejected")
        row = await self.writer.submit(lambda c: c.execute("SELECT payload_json FROM events WHERE kind='app_active'").fetchone())
        self.assertIn('"app":"reader.exe"', row[0])
        count = await self.writer.submit(lambda c: (c.execute("SELECT count(*) FROM events").fetchone()[0],
                                                     c.execute("SELECT count(*) FROM jobs").fetchone()[0]))
        self.assertEqual(count, (2, 2))
        self.latch.pause()
        self.assertEqual(await send(second | {"event_id": str(uuid.uuid4()), "source_event_key": "paused"}), "rejected")
        self.assertTrue(self.latch.drain())
        self.assertTrue(self.latch.resume_if_unchanged(self.latch.generation()))
        await self.writer.submit(partial(revoke_device, token=self.owner.token, csrf=self.owner.csrf,
                                         device_id=device.device_id, now=1016))
        self.assertEqual(await send(event), "rejected")
