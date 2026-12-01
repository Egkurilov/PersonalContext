"""Synthetic secrets must not be persisted by the internal guarded writer."""

import io
import json
import logging
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.visit.batch import InvalidBatch, submit_visit_batch
from personalcontext.privacy.sanitizer.rules import SanitizerContext


class BatchStorageCanaryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare

    async def test_synthetic_canaries_do_not_reach_database_wal_or_diagnostics(self):
        await self.prepare()
        device = self.devices[0]
        canary = "syntheticCanary9472"
        event = synthetic_event(device.device_id, self.source)
        accepted = event | {"payload": event["payload"] | {"url": f"https://example.org/article?token={canary}"}}
        rejected = event | {"event_id": str(uuid.uuid4()), "source_event_key": "forbidden-field",
                            "payload": event["payload"] | {"input": canary}}
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        output = io.StringIO()
        handler = logging.StreamHandler(output)
        logger = logging.getLogger()
        logger.addHandler(handler)
        try:
            with redirect_stdout(output), redirect_stderr(output):
                result = await submit_visit_batch(self.writer, self.latch, device.token, device.device_id,
                    json.dumps([accepted, rejected]).encode(), context, clock=lambda: datetime.fromtimestamp(1016, UTC))
                self.assertEqual(result, ["accepted", "rejected"])
                with self.assertRaises(InvalidBatch):
                    await submit_visit_batch(self.writer, self.latch, device.token, device.device_id,
                                             f'[{{"value":"{canary}",}}]'.encode(), context)
        finally:
            logger.removeHandler(handler)
            handler.close()
        payload = await self.writer.submit(lambda c: c.execute("SELECT payload_json FROM events").fetchone()[0])
        self.assertEqual(json.loads(payload)["url"], "https://example.org/article")
        forbidden = (canary.encode(), device.token.encode())
        files = (self.path, self.path.with_name(self.path.name + "-wal"), self.path.with_name(self.path.name + "-shm"))
        for path in files:
            self.assertTrue(path.is_file(), "Expected SQLite file missing")
            data = path.read_bytes()
            self.assertFalse(any(secret in data for secret in forbidden), "Synthetic secret found in SQLite files")
        self.assertFalse(any(secret.decode() in output.getvalue() for secret in forbidden), "Synthetic secret found in logs")
