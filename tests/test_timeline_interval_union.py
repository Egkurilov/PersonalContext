"""Synthetic measured intervals must not inflate activity or playback."""

import random
import unittest

from personalcontext.timeline.intervals.model import Interval
from personalcontext.timeline.intervals.summary import summarize


def present(rows, device, kind):
    return {t for row in rows if row.device == device and row.kind == kind
            for t in range(row.start_ms, row.end_ms)}


class IntervalUnionTests(unittest.TestCase):
    def test_browser_precedence_and_media_are_not_double_counted(self):
        events = [Interval("device-a", "app_active", 0, 600_000, "measured"),
                  Interval("device-a", "web_active", 0, 480_000, "measured"),
                  Interval("device-a", "media_play", 0, 300_000, "measured")]
        result = summarize(events)
        self.assertEqual(len(result.devices), 1)
        self.assertEqual((result.devices[0].browser_ms, result.devices[0].app_ms,
                          result.devices[0].active_ms, result.devices[0].media_ms), (480_000, 120_000, 600_000, 300_000))
        self.assertEqual((result.wall_ms, result.concurrent), (600_000, False))

    def test_idle_lock_and_cross_device_union(self):
        events = [Interval("a", "app_active", 0, 20, "measured"), Interval("a", "web_active", 3, 15, "measured"),
                  Interval("a", "media_play", 6, 18, "measured"), Interval("a", "idle", 8, 10, "measured"),
                  Interval("a", "lock", 14, 17, "measured"), Interval("b", "app_active", 15, 25, "measured")]
        result = summarize(events)
        a, b = result.devices
        self.assertEqual((a.browser_ms, a.app_ms, a.active_ms, a.media_ms), (9, 6, 15, 7))
        self.assertEqual((b.active_ms, result.wall_ms, result.concurrent), (10, 22, True))
        self.assertEqual(result, summarize(reversed(events)))
        self.assertEqual(result, summarize(events + events))

    def test_invalid_or_unmeasured_intervals_are_rejected(self):
        class FakeQuality:
            def __eq__(self, _other):
                return True
        for args in [("a", "web_visit", 0, 1, "measured"), ("a", "app_active", 0, 0, "measured"),
                     ("a", "app_active", 0, 900_001, "measured"), ("a", "app_active", True, 1, "measured"),
                     ("a", "app_active", 0, None, "measured"), ("a", "app_active", 0, 1, "unknown"),
                     ("a", "app_active", 0, 1, FakeQuality()),
                     ("", "app_active", 0, 1, "measured")]:
            with self.subTest(case=args), self.assertRaises(ValueError):
                Interval(*args)
        self.assertEqual(summarize([]).wall_ms, 0)
        with self.assertRaises(TypeError):
            Interval("a", "app_active", 0, 1)
        with self.assertRaises(TypeError):
            summarize([object()])

    def test_adjacent_evidence_unions_without_filling_unobserved_gaps(self):
        rows = [Interval("a", "app_active", 0, 1000, "measured"), Interval("a", "app_active", 1000, 2000, "measured"),
                Interval("a", "app_active", 7000, 8000, "measured")]
        result = summarize(rows)
        self.assertEqual((result.devices[0].app_ms, result.wall_ms), (3000, 3000))

    def test_randomized_discrete_reference_and_order_independence(self):
        rng = random.Random(261201)
        kinds = ("app_active", "web_active", "media_play", "idle", "lock")
        for _ in range(150):
            rows = []
            for _ in range(rng.randrange(1, 35)):
                start = rng.randrange(0, 40)
                rows.append(Interval(rng.choice(("a", "b", "c")), rng.choice(kinds), start, rng.randrange(start + 1, 51), "measured"))
            result = summarize(rows)
            all_active = set()
            counts = {}
            for device in {row.device for row in rows}:
                blocked = present(rows, device, "idle") | present(rows, device, "lock")
                browser = present(rows, device, "web_active") - blocked
                app = present(rows, device, "app_active") - blocked - browser
                media = present(rows, device, "media_play") - blocked
                active = browser | app
                counts[device] = (len(browser), len(app), len(active), len(media))
                all_active |= active
            for device in result.devices:
                self.assertEqual((device.browser_ms, device.app_ms, device.active_ms, device.media_ms), counts[device.device])
            self.assertEqual(result.wall_ms, len(all_active))
            self.assertEqual(result.concurrent, sum(v[2] for v in counts.values()) > len(all_active))
            rng.shuffle(rows)
            self.assertEqual(result, summarize(rows))
