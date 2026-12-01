"""Clock observations spanning a long pause cannot authorize expiry."""

import unittest

from personalcontext.ingest.deletion.retention_clock import RetentionClockError
from personalcontext.ingest.deletion.retention_queue_clock import RetentionPassClock


class RetentionClockSamplingTests(unittest.TestCase):
    def test_long_pause_between_clock_reads_rejects_the_observation(self):
        observations = [0]

        def wall():
            observations[0] += 1
            return 1000 if observations[0] == 1 else 1110

        def monotonic():
            if observations[0] == 2:
                return 260
            if observations[0] == 1 and initialized[0]:
                return 160
            return 100

        initialized = [False]
        clock = RetentionPassClock(wall, monotonic)
        initialized[0] = True
        with self.assertRaises(RetentionClockError):
            clock.check()

    def test_long_pause_during_initial_observation_rejects_anchor(self):
        monotonic = iter((100, 102))
        with self.assertRaises(RetentionClockError):
            RetentionPassClock(lambda: 1000, lambda: next(monotonic))

    def test_adjacent_monotonic_ticks_are_accepted(self):
        monotonic = iter((100, 101, 160, 161))
        wall = iter((1000, 1060))
        clock = RetentionPassClock(lambda: next(wall), lambda: next(monotonic))
        self.assertEqual(clock.check(), 1060)

    def test_monotonic_reset_inside_observation_fails_closed(self):
        monotonic = iter((100, 100, 160, 159))
        wall = iter((1000, 1060))
        clock = RetentionPassClock(lambda: next(wall), lambda: next(monotonic))
        with self.assertRaises(RetentionClockError):
            clock.check()
