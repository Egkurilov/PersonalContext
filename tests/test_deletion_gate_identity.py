"""A gate lookup must preserve identity validation and marker matching."""

import random
import string
import unittest

from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.ingest.deletion.marker import deletion_marker
from personalcontext.privacy.runtime.latch import CaptureLatch

KEY = b"x" * 32
EVENT = "11111111-1111-4111-8111-111111111111"
SOURCE = "22222222-2222-4222-8222-222222222222"


class DeletionGateIdentityTests(unittest.TestCase):
    def test_gate_matches_authenticated_candidate_lookup(self):
        gate = DeletionGate(None, CaptureLatch())
        gate._key = KEY
        covered = deletion_marker(KEY, EVENT, SOURCE, "synthetic-key")
        rng = random.Random(971)
        values = ["synthetic-key", "other", "", "bad/key", "12345678", "x" * 65]
        values += ["".join(rng.choices(string.ascii_letters + string.digits + "_-/@", k=rng.randrange(70)))
                   for _ in range(1000)]
        for marker in (None, covered):
            gate._events = frozenset({marker.event_mac}) if marker else frozenset()
            gate._sources = frozenset({marker.source_mac}) if marker else frozenset()
            for source_key in values:
                with self.subTest(marked=marker is not None, length=len(source_key)):
                    try:
                        expected = deletion_marker(KEY, EVENT, SOURCE, source_key)
                    except (ValueError, TypeError, UnicodeError):
                        with self.assertRaises((ValueError, TypeError, UnicodeError)):
                            gate.blocks_identity(EVENT, SOURCE, source_key)
                    else:
                        blocked = expected.event_mac in gate._events or expected.source_mac in gate._sources
                        self.assertEqual(gate.blocks_identity(EVENT, SOURCE, source_key), blocked)

    def test_missing_key_and_invalid_identities_fail_closed(self):
        gate = DeletionGate(None, CaptureLatch())
        self.assertTrue(gate.latch.resume_if_unchanged(gate.latch.generation()))
        self.assertFalse(gate.latch.is_paused())
        with self.assertRaises(RuntimeError):
            gate.blocks_identity(EVENT, SOURCE, "safe")
        self.assertTrue(gate.latch.is_paused())
        gate._key = KEY
        for event, source in (("bad", SOURCE), (EVENT, "bad"), (None, SOURCE), (EVENT, None)):
            with self.subTest(event=event, source=source), self.assertRaises(ValueError):
                gate.blocks_identity(event, source, "safe")

    def test_string_subclasses_remain_validated(self):
        class Derived(str):
            pass

        gate = DeletionGate(None, CaptureLatch())
        gate._key = KEY
        self.assertFalse(gate.blocks_identity(Derived(EVENT), Derived(SOURCE), Derived("safe")))
        with self.assertRaises(ValueError):
            gate.blocks_identity(Derived("bad"), Derived(SOURCE), Derived("safe"))
