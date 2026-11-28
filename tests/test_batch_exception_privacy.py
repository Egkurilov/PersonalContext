"""Malformed synthetic batch content must not survive in exception chains."""

import traceback
import unittest

from personalcontext.ingest.visit.batch import InvalidBatch, _parse, submit_visit_batch
from personalcontext.privacy.sanitizer.rules import SanitizerContext


class BatchExceptionPrivacyTests(unittest.TestCase):
    def test_invalid_payload_is_not_retained_as_exception_cause(self):
        canary = "syntheticCanary9472"
        cases = [f'[{{"title":"{canary}",}}]'.encode(),
                 f'[{{"title":"{canary}","key":1,"key":2}}]'.encode(),
                 f'[{{"title":"{canary}","value":NaN}}]'.encode(),
                 ('["' + canary + '"]').encode() + b'\xff',
                 f'{{"value":"{canary}"}}'.encode(),
                 ('["' + canary + '",' + '0,' * 100 + '0]').encode(),
                 ('["' + canary + '"' + ' ' * (1024 * 1024)).encode()]
        for raw in cases:
            with self.subTest(kind=cases.index(raw)):
                try:
                    _parse(raw)
                    self.fail("Invalid batch accepted")
                except InvalidBatch as error:
                    self.assertIsNone(error.__cause__)
                    self.assertIsNone(error.__context__)
                    self.assertNotIn(canary, "".join(traceback.format_exception(error)))
                    for frame, _ in traceback.walk_tb(error.__traceback__):
                        if frame.f_globals.get("__name__") == "personalcontext.ingest.visit.parse":
                            self.assertNotIn(canary, repr(frame.f_locals))


class BatchAsyncExceptionPrivacyTests(unittest.IsolatedAsyncioTestCase):
    async def test_rejected_parse_clears_payload_and_credential_from_batch_frames(self):
        canary = "syntheticCanary9472"
        try:
            await submit_visit_batch(None, None, canary, canary, f'["{canary}",]'.encode(), SanitizerContext())
            self.fail("Invalid batch accepted")
        except InvalidBatch as error:
            self.assertIsNone(error.__cause__)
            self.assertIsNone(error.__context__)
            for frame, _ in traceback.walk_tb(error.__traceback__):
                if frame.f_globals.get("__name__") in {"personalcontext.ingest.visit.batch", "personalcontext.ingest.visit.parse"}:
                    self.assertNotIn(canary, repr(frame.f_locals))
