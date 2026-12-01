"""Synthetic exact time values have bounded ISO-compatible precision."""

import unittest
from fractions import Fraction

from personalcontext.timeline.intervals.model import Interval


class TimelineTimeBoundsTests(unittest.TestCase):
    def test_non_decimal_and_unbounded_precision_are_rejected(self):
        for value in (Fraction(1, 3), Fraction(1, 2**108), Fraction(1, 5**108), Fraction(1, 2**400), True):
            with self.subTest(value_type=type(value).__name__), self.assertRaises(ValueError):
                Interval("a", "app_active", value, 2, "measured")
        self.assertEqual(Interval("a", "app_active", -62_135_596_800_000, -62_135_596_799_999, "measured").start_ms,
                         -62_135_596_800_000)
        self.assertEqual(Interval("a", "app_active", 253_402_300_799_999,
                                  Fraction(2_534_023_007_999_999, 10), "measured").end_ms,
                         Fraction(2_534_023_007_999_999, 10))
        with self.assertRaises(ValueError):
            Interval("a", "app_active", -62_135_596_800_001, -62_135_596_800_000, "measured")
        with self.assertRaises(ValueError):
            Interval("a", "app_active", 253_402_300_799_999, 253_402_300_800_000, "measured")
