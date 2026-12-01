"""Windows metadata cannot be acknowledged after its retention boundary."""

import unittest
from datetime import UTC, datetime
from functools import partial
from unittest.mock import patch

import test_device_capture_guard as fixture
from test_windows_active import windows_event

from personalcontext.ingest.windows import service
from personalcontext.privacy.filters.rules import FilterRules
from personalcontext.privacy.filters.store import save_filters
from personalcontext.privacy.policy_store import PolicyDraft, save_policy
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.sources.registry import create_source, set_source_pause


class WindowsExpiredRetryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.DeviceCaptureGuardTests.asyncSetUp
    asyncTearDown = fixture.DeviceCaptureGuardTests.asyncTearDown

    async def test_expiry_before_commit_rejects_windows_retry(self):
        device = self.devices[0]
        source = await self.writer.submit(partial(create_source, token=self.owner.token, csrf=self.owner.csrf,
                                                   device_id=device.device_id, kind="windows", now=1010))
        await self.writer.submit(partial(save_filters, token=self.owner.token, csrf=self.owner.csrf, expected=1,
                                         rules=FilterRules(allowed_apps=frozenset({"reader.exe"})), now=1011))
        grant = PolicyDraft(False, 600, frozenset({source.source_id}), frozenset(),
                            frozenset({(source.source_id, "metadata")}))
        await self.writer.submit(partial(save_policy, token=self.owner.token, csrf=self.owner.csrf,
                                         expected_version=2, draft=grant, now=1012))
        await self.writer.submit(partial(set_source_pause, token=self.owner.token, csrf=self.owner.csrf,
                                         source_id=source.source_id, expected_revision=1, paused=False, now=1014))
        context = SanitizerContext(allowed_apps=frozenset({"reader.exe"}), private=False, sensitivity="ordinary")
        event = windows_event(device.device_id, source.source_id)
        moment = [1018]
        clock = lambda: datetime.fromtimestamp(moment[0], UTC)
        args = (self.writer, self.latch, device.token, device.device_id, event, context)
        self.assertEqual(await service.submit_app_active(*args, clock=clock), "accepted")
        await self.writer.submit(lambda connection: connection.execute("UPDATE events SET expires_at=1020"))
        original = service.record_app

        def advance(*args):
            result = original(*args)
            moment[0] = 1020
            return result

        moment[0] = 1019
        with patch.object(service, "record_app", side_effect=advance):
            self.assertEqual(await service.submit_app_active(*args, clock=clock), "rejected")
        counts = await self.writer.submit(lambda c: (c.execute("SELECT count(*) FROM events").fetchone()[0],
                                                       c.execute("SELECT count(*) FROM jobs").fetchone()[0]))
        self.assertEqual(counts, (1, 1))

    async def test_policy_expiry_during_final_check_rolls_back_windows(self):
        device = self.devices[0]
        source = await self.writer.submit(partial(create_source, token=self.owner.token, csrf=self.owner.csrf,
                                                   device_id=device.device_id, kind="windows", now=1010))
        await self.writer.submit(partial(save_filters, token=self.owner.token, csrf=self.owner.csrf, expected=1,
                                         rules=FilterRules(allowed_apps=frozenset({"reader.exe"})), now=1011))
        grant = PolicyDraft(False, 600, frozenset({source.source_id}), frozenset(),
                            frozenset({(source.source_id, "metadata")}))
        await self.writer.submit(partial(save_policy, token=self.owner.token, csrf=self.owner.csrf,
                                         expected_version=2, draft=grant, now=1012))
        await self.writer.submit(partial(set_source_pause, token=self.owner.token, csrf=self.owner.csrf,
                                         source_id=source.source_id, expected_revision=1, paused=False, now=1014))
        context = SanitizerContext(allowed_apps=frozenset({"reader.exe"}), private=False, sensitivity="ordinary")
        event = windows_event(device.device_id, source.source_id)
        moment = [1018]
        original = service.matches_live

        def advance(*args):
            result = original(*args)
            moment[0] = 1612
            return result

        with patch.object(service, "matches_live", side_effect=advance):
            result = await service.submit_app_active(self.writer, self.latch, device.token, device.device_id,
                                                      event, context, clock=lambda: datetime.fromtimestamp(moment[0], UTC))
        self.assertEqual(result, "rejected")
        counts = await self.writer.submit(lambda c: (c.execute("SELECT count(*) FROM events").fetchone()[0],
                                                       c.execute("SELECT count(*) FROM jobs").fetchone()[0]))
        self.assertEqual(counts, (0, 0))
