"""Exact UTC timestamp parsing preserves arbitrary fractional precision."""

import random
import unittest
from datetime import datetime
from fractions import Fraction

from personalcontext.contracts.event_temporal import _instant


def reference(value: str) -> Fraction:
    whole = datetime.fromisoformat(value[:19])
    elapsed = whole - datetime(1, 1, 1)
    seconds = elapsed.days * 86400 + elapsed.seconds
    fraction = value[19:].split("Z")[0].split("+")[0]
    return Fraction(seconds) + (Fraction(fraction) if fraction else 0)


class EventTemporalPrecisionTests(unittest.TestCase):
    def test_exact_value_matches_reference_for_synthetic_fractions(self):
        rng = random.Random(971)
        for i in range(5000):
            length = rng.randrange(0, 100)
            digits = "".join(str(rng.randrange(10)) for _ in range(length))
            date = ("0001-01-01T00:00:00", "2026-03-04T05:06:07", "9999-12-31T23:59:59")[i % 3]
            value = date + ("." + digits if digits else "") + ("Z" if i % 2 else "+00:00")
            self.assertEqual(_instant(value), reference(value))
        value = "2026-03-04T05:06:07." + "0" * 106 + "1Z"
        self.assertEqual(len(value), 128)
        self.assertEqual(_instant(value), reference(value))

    def test_rejects_malformed_and_non_utc_timestamp(self):
        for value in ("", "2026-02-30T00:00:00Z", "2026-01-01T00:00:00. Z", "2026-01-01T00:00:00+01:00"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                _instant(value)
