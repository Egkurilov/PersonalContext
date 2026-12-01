"""A rejected final status check must not signal a storage failure."""

import asyncio
import threading
import unittest
from unittest.mock import patch

import test_writer_ledger_token as fixture

from personalcontext.ingest.deletion.capacity_status import http as capacity_http
from personalcontext.jobs import status_http
from personalcontext.jobs.queue_admission import WriterOverloaded


class StatusBackpressureTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WriterLedgerTokenTests.asyncSetUp
    asyncTearDown = fixture.WriterLedgerTokenTests.asyncTearDown

    async def test_full_queue_rejects_final_checks_without_storage_failure(self):
        for module, call, snapshot in (
            (capacity_http, capacity_http._read, {"observed_at": 1}),
            (status_http, status_http._guarded_count, object()),
        ):
            with self.subTest(module=module.__name__):
                entered, release = threading.Event(), threading.Event()
                pending = []

                def block(_db, started=entered, gate=release):
                    started.set()
                    if not gate.wait(5):
                        raise RuntimeError("Synthetic timeout")

                try:
                    pending.append(self.writer.submit_future(block))
                    self.assertTrue(await asyncio.to_thread(entered.wait, 2))
                    pending.extend(self.writer.submit_future(lambda _db: None) for _ in range(self.writer.queue.maxsize))
                    with (patch.object(module, "scan", return_value=snapshot),
                          patch.object(self.writer, "on_storage_failure") as failed,
                          self.assertRaises(WriterOverloaded)):
                        await call(self.writer, "synthetic", object())
                    failed.assert_not_called()
                finally:
                    release.set()
                    await asyncio.gather(*(asyncio.wrap_future(future) for future in pending))
