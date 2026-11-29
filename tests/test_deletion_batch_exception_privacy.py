"""Malformed guarded batches must not retain raw input in internal traceback frames."""

import traceback
import unittest
from pathlib import Path

from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch
from personalcontext.ingest.visit.batch import InvalidBatch
from personalcontext.privacy.sanitizer.rules import SanitizerContext


class GuardedBatchExceptionPrivacyTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_payload_clears_wrapper_and_parser_frames(self):
        canary = "syntheticCanary9472"
        try:
            await submit_journal_guarded_batch(None, None, canary, canary, f'["{canary}",]'.encode(),
                                               SanitizerContext(), root=Path("synthetic"))
            self.fail("Invalid batch accepted")
        except InvalidBatch as error:
            self.assertIsNone(error.__cause__)
            self.assertIsNone(error.__context__)
            for frame, _ in traceback.walk_tb(error.__traceback__):
                if frame.f_globals.get("__name__") in {"personalcontext.ingest.deletion.guarded_batch",
                                                       "personalcontext.ingest.visit.batch",
                                                       "personalcontext.ingest.visit.parse"}:
                    self.assertNotIn(canary, repr(frame.f_locals))
