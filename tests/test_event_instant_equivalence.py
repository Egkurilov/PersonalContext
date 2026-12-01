"""UTC parsing preserves exact fractions and rejects invalid calendar values."""

import random
import re
import unittest
from datetime import datetime
from fractions import Fraction

from personalcontext.contracts.event_temporal import UTC_PATTERN, _instant


def reference(value):
    if re.fullmatch(UTC_PATTERN, value) is None:
        raise ValueError("Invalid UTC timestamp")
    whole = datetime.strptime(value[:19], "%Y-%m-%dT%H:%M:%S")
    elapsed = whole - datetime(1, 1, 1)
    fraction = value[19:].split("Z")[0].split("+")[0]
    return Fraction(elapsed.days * 86400 + elapsed.seconds) + (Fraction(fraction) if fraction else 0)


class EventInstantEquivalenceTests(unittest.TestCase):
    def test_calendar_boundaries_and_exact_fractions(self):
        values = ["0001-01-01T00:00:00Z", "9999-12-31T23:59:59.999999999999999999Z",
                  "2000-02-29T23:59:59.000000000001+00:00", "1900-02-29T00:00:00Z",
                  "2024-02-30T00:00:00Z", "0000-01-01T00:00:00Z", "2026-01-01T24:00:00Z",
                  "2026-01-01T12:00:60Z", "2026-01-01 12:00:00Z", "2026-01-01T12:00:00+01:00"]
        generator = random.Random(31415)
        for _ in range(2000):
            year, month, day = generator.randint(1, 9999), generator.randint(1, 12), generator.randint(1, 31)
            hour, minute, second = generator.randrange(24), generator.randrange(60), generator.randrange(60)
            fraction = generator.choice(("", ".000000000001", ".999999999999"))
            zone = generator.choice(("Z", "+00:00"))
            values.append(f"{year:04}-{month:02}-{day:02}T{hour:02}:{minute:02}:{second:02}{fraction}{zone}")
        for value in values:
            with self.subTest(value=value):
                try:
                    expected = reference(value)
                except ValueError:
                    with self.assertRaises(ValueError):
                        _instant(value)
                else:
                    self.assertEqual(_instant(value), expected)
