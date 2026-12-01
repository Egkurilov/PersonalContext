"""Recover only authenticated journal extensions after an interrupted checkpoint write."""

import secrets
import unittest
import uuid
from dataclasses import replace

from personalcontext.ingest.deletion.chain import append_marker, new_chain, read_chain
from personalcontext.ingest.deletion.marker import deletion_marker
from personalcontext.ingest.deletion.recovery import recover_extension


class DeletionJournalRecoveryTests(unittest.TestCase):
    def test_recover_complete_authenticated_suffix(self):
        key, source = secrets.token_bytes(32), str(uuid.uuid4())
        markers = [deletion_marker(key, str(uuid.uuid4()), source, f"synthetic-{n}") for n in range(3)]
        empty, genesis = new_chain(key)
        first, checkpoint = append_marker(key, empty, genesis, markers[0])
        second, after_second = append_marker(key, first, checkpoint, markers[1])
        third, latest = append_marker(key, second, after_second, markers[2])
        suffix, recovered = recover_extension(key, third, checkpoint)
        self.assertEqual(suffix, tuple(markers[1:]))
        self.assertEqual(recovered, latest)
        self.assertEqual(read_chain(key, third, recovered), tuple(markers))
        self.assertEqual(recover_extension(key, first, checkpoint), ((), checkpoint))

    def test_reject_truncation_corruption_wrong_anchor_and_key(self):
        key, source = secrets.token_bytes(32), str(uuid.uuid4())
        marker = deletion_marker(key, str(uuid.uuid4()), source, "synthetic-key")
        empty, genesis = new_chain(key)
        first, first_checkpoint = append_marker(key, empty, genesis, marker)
        second, _ = append_marker(key, first, first_checkpoint, marker)
        damaged_prefix, damaged_suffix = bytearray(second), bytearray(second)
        damaged_prefix[len(empty) + 1] ^= 1
        damaged_suffix[-1] ^= 1
        for raw in (empty, first[:-1], second[:-1], bytes(damaged_prefix), bytes(damaged_suffix)):
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                recover_extension(key, raw, first_checkpoint)
        for anchor in (None, replace(first_checkpoint, head=secrets.token_bytes(32)),
                       replace(first_checkpoint, count=True)):
            with self.subTest(anchor=repr(anchor)), self.assertRaises(ValueError):
                recover_extension(key, second, anchor)
        with self.assertRaises(ValueError):
            recover_extension(secrets.token_bytes(32), second, first_checkpoint)
