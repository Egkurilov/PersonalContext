"""Exercise the tray pause against a journal-guarded synthetic local source."""

import asyncio
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import uuid
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_device_capture_guard as fixture
from test_tls_file_acl import protect_fixture
from test_windows_active import windows_event

from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch
from personalcontext.ingest.deletion.store import initialize_store
from personalcontext.privacy.filters.rules import FilterRules
from personalcontext.privacy.filters.store import save_filters
from personalcontext.privacy.policy_store import PolicyDraft, load_policy, save_policy
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.sources.registry import create_source, set_source_pause
from personalcontext.windows.pause_capture import PauseCapture


@unittest.skipUnless(sys.platform == "win32", "Windows journal and tray action required")
class TrayPauseSyntheticIngestTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.DeviceCaptureGuardTests.asyncSetUp
    asyncTearDown = fixture.DeviceCaptureGuardTests.asyncTearDown

    async def test_local_pause_stops_synthetic_source_and_preserves_committed_event(self):
        device = self.devices[0]
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            root.mkdir()
            protect_fixture(root.parent, root)
            initialize_store(root)
            self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                             csrf=self.owner.csrf, now=1011)))
            source = await self.writer.submit(partial(create_source, token=self.owner.token, csrf=self.owner.csrf,
                                                       device_id=device.device_id, kind="windows", now=1011))
            self.assertEqual(source.status, "ok")
            event = windows_event(device.device_id, source.source_id)
            context = SanitizerContext(allowed_apps=frozenset({"reader.exe"}), private=False, sensitivity="ordinary")

            async def submit(value):
                return await submit_journal_guarded_batch(self.writer, self.latch, device.token, device.device_id,
                    json.dumps([value]).encode(), context, root=root, clock=lambda: datetime.fromtimestamp(1016, UTC))

            self.assertEqual(await submit(event), ["rejected"])
            await self.writer.submit(partial(save_filters, token=self.owner.token, csrf=self.owner.csrf, expected=1,
                rules=FilterRules(allowed_apps=frozenset({"reader.exe"})), now=1011))
            draft = PolicyDraft(False, 600, frozenset({source.source_id}), frozenset(),
                                frozenset({(source.source_id, "metadata")}))
            saved = await self.writer.submit(partial(save_policy, token=self.owner.token, csrf=self.owner.csrf,
                                                      expected_version=2, draft=draft, now=1012))
            self.assertEqual(saved.status, "ok")
            await self.writer.submit(partial(set_source_pause, token=self.owner.token, csrf=self.owner.csrf,
                                             source_id=source.source_id, expected_revision=1, paused=False, now=1014))
            self.assertFalse(self.latch.is_paused())
            self.assertEqual(await submit(event), ["accepted"])
            state = SimpleNamespace(scheduler=SimpleNamespace(writer=self.writer), loop=asyncio.get_running_loop(),
                                    capture_latch=self.latch)
            notified = threading.Event()
            with patch("win32api.MessageBox", side_effect=lambda *_args: notified.set()):
                before = time.monotonic()
                PauseCapture(SimpleNamespace(state=state)).open()
                self.assertLess(time.monotonic() - before, 1)
                self.assertTrue(self.latch.is_paused())
                second = event | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-second"}
                self.assertEqual(await submit(second), ["rejected"])
                self.assertTrue(await asyncio.to_thread(notified.wait, 5))
            self.assertTrue((await self.writer.submit(load_policy)).paused)
            counts = await self.writer.submit(lambda c: (c.execute("SELECT count(*) FROM events").fetchone()[0],
                                                          c.execute("SELECT count(*) FROM jobs").fetchone()[0]))
            self.assertEqual(counts, (1, 1))
