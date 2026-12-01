"""Clock recovery cannot replace another pending privacy recovery."""

import unittest

from personalcontext.ingest.deletion.clock_recovery.latch import reserve, reserved
from personalcontext.privacy.runtime.latch import CaptureLatch


class RetentionClockRecoveryLatchTests(unittest.TestCase):
    def test_existing_recovery_is_not_replaced(self):
        latch = CaptureLatch()
        prior = latch.require_recovery()
        self.assertIsNone(reserve(latch))
        self.assertTrue(latch.recovery_completed(prior))

    def test_reservation_stays_paused_and_is_invalidated_by_later_pause(self):
        latch = CaptureLatch()
        token = reserve(latch)
        self.assertIsNotNone(token)
        self.assertFalse(reserved(latch, token))
        self.assertTrue(latch.drain())
        self.assertTrue(reserved(latch, token))
        self.assertFalse(latch.resume_if_unchanged(latch.generation()))
        latch.pause()
        self.assertFalse(reserved(latch, token))
