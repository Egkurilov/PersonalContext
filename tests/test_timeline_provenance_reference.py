"""A discrete synthetic reference checks evidence coverage and quality."""

import random
import unittest

from personalcontext.timeline.segments.build import build_slices
from personalcontext.timeline.segments.model import EvidenceInterval


def expected_quality(values):
    qualities = {value.quality for value in values}
    if "imported" in qualities and len(qualities) > 1:
        return "mixed"
    rank = {"measured": 0, "imported": 1, "estimated": 2, "unknown": 3}
    return min(qualities, key=rank.get)


class ProvenanceReferenceTests(unittest.TestCase):
    def test_randomized_evidence_and_quality_at_each_tick(self):
        rng = random.Random(261203)
        kinds = ("app_active", "web_active", "media_play", "idle", "lock")
        qualities = ("measured", "imported", "estimated", "unknown")
        for _ in range(120):
            events = []
            for number in range(rng.randrange(1, 25)):
                kind, start = rng.choice(kinds), rng.randrange(0, 25)
                end = rng.randrange(start + 1, 31)
                quality = "measured" if kind == "media_play" else rng.choice(qualities)
                events.append(EvidenceInterval(f"00000000-0000-4000-8000-{number:012x}",
                    rng.choice(("a", "b")), kind, start, end, end - start, quality, rng.randrange(1, 4)))
            slices = build_slices(events + [events[0]])
            for device in ("a", "b"):
                for tick in range(30):
                    active = [e for e in events if e.device == device and e.start_ms <= tick < e.end_ms]
                    found = [s for s in slices if s.device == device and s.start_ms <= tick < s.end_ms]
                    if not active:
                        self.assertEqual(found, [])
                        continue
                    self.assertEqual(len(found), 1)
                    result = found[0]
                    activity = [e for e in active if e.kind in ("app_active", "web_active")]
                    blocked = [e for e in active if e.kind in ("idle", "lock")]
                    media = [e for e in active if e.kind == "media_play"]
                    for actual, expected in ((result.activity_evidence, activity), (result.blocker_evidence, blocked),
                                             (result.media_evidence, media)):
                        self.assertEqual({(e.event_id, e.quality, e.policy_version) for e in actual},
                                         {(e.event_id, e.quality, e.policy_version) for e in expected})
                    browsers = [e for e in activity if e.kind == "web_active"]
                    kind = None if blocked or not activity else "web_active" if browsers else "app_active"
                    self.assertEqual(result.activity_kind, kind)
                    if kind is not None:
                        self.assertEqual(result.activity_quality, expected_quality(activity))
                        self.assertEqual(result.attribution_quality, expected_quality(browsers or activity))
                    else:
                        self.assertIsNone(result.activity_quality)
                        self.assertIsNone(result.attribution_quality)
