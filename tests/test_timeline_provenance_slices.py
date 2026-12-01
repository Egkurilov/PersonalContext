"""Synthetic slices retain evidence, quality and blocking intervals."""

import random
import unittest
from unittest.mock import patch

from personalcontext.timeline.intervals.model import Interval
from personalcontext.timeline.intervals.summary import summarize
from personalcontext.timeline.segments.build import build_slices
from personalcontext.timeline.segments.model import EvidenceInterval


def item(number, kind, start, end, quality="measured", device="a", policy_version=1):
    return EvidenceInterval(f"00000000-0000-4000-8000-{number:012x}", device, kind,
                            start, end, end - start, quality, policy_version)


class ProvenanceSlicesTests(unittest.TestCase):
    def test_overlap_preserves_evidence_quality_and_blocker(self):
        app = item(1, "app_active", 0, 10)
        browser = item(2, "web_active", 0, 8, "estimated")
        media = item(3, "media_play", 2, 7)
        idle = item(4, "idle", 4, 6, "unknown")
        rows = build_slices([app, browser, media, idle])
        self.assertEqual([(v.start_ms, v.end_ms) for v in rows], [(0, 2), (2, 4), (4, 6), (6, 7), (7, 8), (8, 10)])
        first = rows[0]
        self.assertEqual((first.activity_kind, first.activity_quality, first.attribution_quality),
                         ("web_active", "measured", "estimated"))
        self.assertEqual({e.event_id for e in first.activity_evidence}, {app.event_id, browser.event_id})
        self.assertEqual({e.event_id for e in rows[1].media_evidence}, {media.event_id})
        blocked = rows[2]
        self.assertIsNone(blocked.activity_kind)
        self.assertIsNone(blocked.activity_quality)
        self.assertEqual({e.event_id for e in blocked.blocker_evidence}, {idle.event_id})
        self.assertEqual({e.event_id for e in blocked.activity_evidence}, {app.event_id, browser.event_id})
        self.assertEqual({e.event_id for e in blocked.media_evidence}, {media.event_id})
        self.assertEqual((rows[-1].activity_kind, rows[-1].activity_quality), ("app_active", "measured"))

    def test_retries_reordering_and_conflicts(self):
        a, b = item(1, "app_active", 0, 10), item(2, "web_active", 5, 15, device="b")
        expected = build_slices([a, b])
        self.assertEqual(expected, build_slices([b, a, a]))
        with self.assertRaises(ValueError):
            build_slices([a, item(1, "app_active", 0, 11)])
        self.assertNotIn(a.event_id, repr(expected[0]))

    def test_policy_versions_remain_attached_across_overlap_boundaries(self):
        first = item(1, "app_active", 0, 10, policy_version=1)
        second = item(2, "app_active", 5, 15, policy_version=2)
        slices = build_slices([first, second])
        self.assertEqual([(s.start_ms, s.end_ms) for s in slices], [(0, 5), (5, 10), (10, 15)])
        self.assertEqual([{e.policy_version for e in s.activity_evidence} for s in slices], [{1}, {1, 2}, {2}])
        with self.assertRaises(ValueError):
            build_slices([first, item(1, "app_active", 0, 10, policy_version=2)])

    def test_invalid_or_unmeasured_duration_cannot_be_fabricated(self):
        valid = item(1, "app_active", 0, 10)
        for values in [("invalid", "a", "app_active", 0, 10, 10, "measured", 1),
                       (valid.event_id, "a", "app_active", 0, 10, None, "unknown", 1),
                       (valid.event_id, "a", "app_active", 0, 10, 9, "estimated", 1),
                       (valid.event_id, "a", "app_active", 0, 10, 10, "unsupported", 1),
                       (valid.event_id, "a", "media_play", 0, 10, 10, "estimated", 1),
                       (valid.event_id, "a", "web_visit", 0, 10, 10, "measured", 1),
                       (valid.event_id, "a", "app_active", 0, 10, 10, "measured", 0),
                       ("AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA", "a", "app_active", 0, 10, 10, "measured", 1)]:
            with self.subTest(case=values[2:]), self.assertRaises(ValueError):
                EvidenceInterval(*values)
        with self.assertRaises(TypeError):
            build_slices([object()])
        version7 = EvidenceInterval("018f0010-0000-7000-8000-000000000001", "a", "app_active", 0, 1, 1, "unknown", 1)
        self.assertEqual(build_slices([version7])[0].activity_quality, "unknown")

    def test_limits_fail_without_partial_results(self):
        a, b = item(1, "app_active", 0, 10), item(2, "web_active", 1, 9)
        for name in ("_MAX_INPUT", "_MAX_OPEN", "_MAX_SLICES", "_MAX_REFERENCES"):
            with (self.subTest(limit=name), patch(f"personalcontext.timeline.segments.build.{name}", 1),
                  self.assertRaises(ValueError)):
                build_slices([a, b])

    def test_measured_slices_agree_with_existing_union(self):
        rng = random.Random(261202)
        kinds = ("app_active", "web_active", "media_play", "idle", "lock")
        for _ in range(100):
            events = []
            for number in range(rng.randrange(1, 30)):
                start = rng.randrange(0, 40)
                events.append(item(number, rng.choice(kinds), start, rng.randrange(start + 1, 51), device=rng.choice(("a", "b"))))
            aggregate = summarize(Interval(e.device, e.kind, e.start_ms, e.end_ms, "measured") for e in events)
            slices = build_slices(events)
            for device in aggregate.devices:
                selected = [s for s in slices if s.device == device.device]
                browser = sum(s.end_ms - s.start_ms for s in selected if s.activity_kind == "web_active")
                app = sum(s.end_ms - s.start_ms for s in selected if s.activity_kind == "app_active")
                media = sum(s.end_ms - s.start_ms for s in selected if s.media_evidence and not s.blocker_evidence)
                self.assertEqual((browser, app, media), (device.browser_ms, device.app_ms, device.media_ms))
            rng.shuffle(events)
            self.assertEqual(slices, build_slices(events))
