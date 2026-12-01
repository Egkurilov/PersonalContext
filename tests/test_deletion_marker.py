"""Only validated event identity is retained in keyed deletion markers."""

import hashlib
import hmac
import secrets
import unittest
import uuid
from dataclasses import replace

from personalcontext.ingest.deletion.marker import (
    _identity_macs,
    deletion_marker,
    matches_marker,
)


class DeletionMarkerTests(unittest.TestCase):
    def test_matching_identities_preserve_marker_values_and_validation(self):
        key = bytes(range(32))
        event, source = "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"
        identities = _identity_macs(key, event, source, "synthetic-key")
        self.assertEqual(identities, (
            hmac.digest(key, b"PersonalContext/deletion/event/v1\x00" + uuid.UUID(event).bytes, hashlib.sha256),
            hmac.digest(key, b"PersonalContext/deletion/source-key/v1\x00" + uuid.UUID(source).bytes
                        + b"synthetic-key", hashlib.sha256)))
        for first, second in ((event, source), (event.upper(), source.upper())):
            marker = deletion_marker(key, first, second, "synthetic-key")
            self.assertEqual(_identity_macs(key, first, second, "synthetic-key"),
                             (marker.event_mac, marker.source_mac))
        for args in ((b"bad", event, source, "synthetic-key"),
                     (key, "bad", source, "synthetic-key"),
                     (key, event, "bad", "synthetic-key"),
                     (key, event, source, "password=synthetic")):
            with self.subTest(case=args), self.assertRaises(ValueError):
                _identity_macs(*args)

    def test_matches_either_identity_but_separates_sources_and_keys(self):
        key, other_key = secrets.token_bytes(32), secrets.token_bytes(32)
        event, other_event, source, other_source = (str(uuid.uuid4()) for _ in range(4))
        marker = deletion_marker(key, event, source, "synthetic-key")
        self.assertTrue(matches_marker(marker, key, event, other_source, "different-key"))
        self.assertTrue(matches_marker(marker, key, other_event, source, "synthetic-key"))
        self.assertFalse(matches_marker(marker, key, other_event, other_source, "synthetic-key"))
        self.assertFalse(matches_marker(marker, key, other_event, source, "different-key"))
        with self.assertRaises(ValueError):
            matches_marker(marker, other_key, event, source, "synthetic-key")
        self.assertEqual(marker, deletion_marker(key, event.upper(), source.upper(), "synthetic-key"))
        self.assertNotEqual(marker.event_mac, marker.source_mac)

    def test_markers_do_not_retain_raw_identity_or_invalid_input(self):
        key, event, source = secrets.token_bytes(32), str(uuid.uuid4()), str(uuid.uuid4())
        raw_key = "synthetic-source-key"
        marker = deletion_marker(key, event, source, raw_key)
        for value in (event, source, raw_key, key.hex()):
            self.assertNotIn(value, repr(marker))
        for bad in (None, b"", b"x" * 31, b"x" * 33, "not-bytes"):
            with self.subTest(case=type(bad).__name__), self.assertRaises(ValueError):
                deletion_marker(bad, event, source, raw_key)
        for bad in (None, "", "not-a-uuid", "00000000-0000-1000-8000-000000000000"):
            with self.subTest(case=repr(bad)), self.assertRaises(ValueError):
                deletion_marker(key, bad, source, raw_key)
        for bad in ("", "a/b", "password=synthetic", "x" * 65, None):
            with self.subTest(case=repr(bad)), self.assertRaises(ValueError):
                deletion_marker(key, event, source, bad)

    def test_malformed_marker_fails_closed(self):
        key, event, source = secrets.token_bytes(32), str(uuid.uuid4()), str(uuid.uuid4())
        for value in (None, (b"x", b"y"), b"x" * 64):
            with self.subTest(case=type(value).__name__), self.assertRaises(ValueError):
                matches_marker(value, key, event, source, "synthetic-key")
        marker = deletion_marker(key, event, source, "synthetic-key")
        for name in ("event_mac", "source_mac", "integrity_mac"):
            tampered = replace(marker, **{name: secrets.token_bytes(32)})
            with self.subTest(field=name), self.assertRaises(ValueError):
                matches_marker(tampered, key, event, source, "synthetic-key")
