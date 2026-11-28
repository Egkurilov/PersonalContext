"""An authenticated checkpoint detects tampering, truncation and reordering."""

import secrets
import unittest
import uuid
from dataclasses import replace

from personalcontext.ingest.deletion.chain import (
    append_marker,
    new_chain,
    prepare_record,
    read_chain,
)
from personalcontext.ingest.deletion.marker import deletion_marker


class DeletionJournalChainTests(unittest.TestCase):
    def setUp(self):
        self.key = secrets.token_bytes(32)
        self.source = str(uuid.uuid4())
        self.first = deletion_marker(self.key, str(uuid.uuid4()), self.source, "synthetic-first")
        self.second = deletion_marker(self.key, str(uuid.uuid4()), self.source, "synthetic-second")

    def test_append_and_verify_against_latest_checkpoint(self):
        empty, genesis = new_chain(self.key)
        once, checkpoint_one = append_marker(self.key, empty, genesis, self.first)
        twice, checkpoint_two = append_marker(self.key, once, checkpoint_one, self.second)
        self.assertEqual(read_chain(self.key, empty, genesis), ())
        self.assertEqual(read_chain(self.key, twice, checkpoint_two), (self.first, self.second))
        for data, checkpoint in ((empty, checkpoint_two), (once, checkpoint_two), (twice, checkpoint_one)):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                read_chain(self.key, data, checkpoint)
        with self.assertRaises(ValueError):
            append_marker(self.key, once, checkpoint_two, self.first)

    def test_corruption_reordering_foreign_key_and_foreign_generation_rejected(self):
        empty, genesis = new_chain(self.key)
        once, one = append_marker(self.key, empty, genesis, self.first)
        twice, two = append_marker(self.key, once, one, self.second)
        mutated = bytearray(twice)
        mutated[-40] ^= 1
        header_size, record_size = len(empty), len(once) - len(empty)
        reordered = twice[:header_size] + twice[header_size + record_size:] + twice[header_size:header_size + record_size]
        for value in (bytes(mutated), reordered, twice[:-1], twice + b"x"):
            with self.subTest(size=len(value)), self.assertRaises(ValueError):
                read_chain(self.key, value, two)
        with self.assertRaises(ValueError):
            read_chain(secrets.token_bytes(32), twice, two)
        _, another_genesis = new_chain(self.key)
        with self.assertRaises(ValueError):
            read_chain(self.key, empty, another_genesis)

    def test_invalid_marker_and_checkpoint_rejected(self):
        chain, checkpoint = new_chain(self.key)
        foreign = deletion_marker(secrets.token_bytes(32), str(uuid.uuid4()), self.source, "synthetic-key")
        with self.assertRaises(ValueError):
            append_marker(self.key, chain, checkpoint, foreign)
        for invalid in (None, b"", (0, b"x")):
            with self.subTest(kind=type(invalid).__name__), self.assertRaises(ValueError):
                read_chain(self.key, chain, invalid)
        for invalid in (replace(checkpoint, head=secrets.token_bytes(32)), replace(checkpoint, count=True),
                        replace(checkpoint, generation=b"short")):
            with self.subTest(checkpoint=repr(invalid)), self.assertRaises(ValueError):
                read_chain(self.key, chain, invalid)

    def test_streaming_record_matches_full_append_and_rejects_forged_checkpoint(self):
        chain, checkpoint = new_chain(self.key)
        first, first_checkpoint = append_marker(self.key, chain, checkpoint, self.first)
        record, next_checkpoint = prepare_record(self.key, first_checkpoint, self.second)
        expected, expected_checkpoint = append_marker(self.key, first, first_checkpoint, self.second)
        self.assertEqual(first + record, expected)
        self.assertEqual(next_checkpoint, expected_checkpoint)
        for forged in (replace(first_checkpoint, count=0), replace(first_checkpoint, head=secrets.token_bytes(32)),
                       replace(first_checkpoint, generation=secrets.token_bytes(16)),
                       replace(first_checkpoint, authenticator=secrets.token_bytes(32))):
            with self.subTest(checkpoint=repr(forged)), self.assertRaises(ValueError):
                prepare_record(self.key, forged, self.second)
        with self.assertRaises(ValueError):
            prepare_record(secrets.token_bytes(32), first_checkpoint, self.second)
