"""Recovery blocks are independent from ordinary pause and resume."""

import unittest

from personalcontext.privacy.runtime.latch import CaptureLatch


class LatchRecoveryTests(unittest.TestCase):
    def test_only_matching_recovery_unblocks_resume(self):
        latch = CaptureLatch()
        first = latch.require_recovery()
        self.assertFalse(latch.recovery_completed(True))
        self.assertTrue(latch.drain())
        self.assertFalse(latch.resume_if_unchanged(first))
        second = latch.require_recovery()
        self.assertFalse(latch.recovery_completed(first))
        self.assertTrue(latch.drain())
        self.assertFalse(latch.resume_if_unchanged(second))
        self.assertTrue(latch.recovery_completed(second))
        self.assertTrue(latch.resume_if_unchanged(second))

    def test_new_pause_remains_effective_after_recovery(self):
        latch = CaptureLatch()
        token = latch.require_recovery()
        latch.pause()
        self.assertTrue(latch.recovery_completed(token))
        self.assertFalse(latch.resume_if_unchanged(token))
        self.assertTrue(latch.is_paused())
