"""Use real user-bound DPAPI for synthetic deletion marker keys."""

import secrets
import sys
import unittest
import uuid

from personalcontext.ingest.deletion.chain_vault import (
    append_protected,
    new_protected_chain,
    prepare_protected_record,
    read_protected,
    recover_protected,
)
from personalcontext.ingest.deletion.key_vault import (
    create_key,
    marker_from_key,
    matches_from_key,
)
from personalcontext.network.tls_vault import seal_passphrase


@unittest.skipUnless(sys.platform == "win32", "Windows user-bound DPAPI is required")
class DeletionMarkerDpapiTests(unittest.TestCase):
    def test_roundtrip_binding_and_purpose_separation(self):
        event, other, source = (str(uuid.uuid4()) for _ in range(3))
        protected = create_key()
        marker = marker_from_key(protected, event, source, "synthetic-key")
        self.assertTrue(matches_from_key(marker, protected, other, source, "synthetic-key"))
        with self.assertRaises(ValueError):
            matches_from_key(marker, create_key(), event, source, "synthetic-key")
        other_purpose = seal_passphrase(secrets.token_bytes(32))
        with self.assertRaises(ValueError):
            marker_from_key(other_purpose, event, source, "synthetic-key")
        corrupt = bytearray(protected)
        corrupt[len(corrupt) // 2] ^= 1
        with self.assertRaises(ValueError):
            matches_from_key(marker, bytes(corrupt), event, source, "synthetic-key")

    def test_invalid_key_fails_closed(self):
        event, source = str(uuid.uuid4()), str(uuid.uuid4())
        for bad in (None, b"", b"not-a-dpapi-blob", b"x" * 8193):
            with self.subTest(case=type(bad).__name__), self.assertRaises(ValueError):
                marker_from_key(bad, event, source, "synthetic-key")

    def test_authenticated_chain_with_user_bound_key(self):
        protected = create_key()
        event, source = str(uuid.uuid4()), str(uuid.uuid4())
        marker = marker_from_key(protected, event, source, "synthetic-key")
        chain, initial = new_protected_chain(protected)
        updated, current = append_protected(protected, chain, initial, marker)
        record, prepared = prepare_protected_record(protected, initial, marker)
        self.assertEqual((chain + record, prepared), (updated, current))
        self.assertEqual(read_protected(protected, updated, current), (marker,))
        self.assertEqual(recover_protected(protected, updated, initial), ((marker,), current))
        with self.assertRaises(ValueError):
            recover_protected(protected, updated[:-1], initial)
        with self.assertRaises(ValueError):
            read_protected(protected, chain, current)
        with self.assertRaises(ValueError):
            read_protected(create_key(), updated, current)
