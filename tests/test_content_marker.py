"""Content-only markers cannot suppress the parent metadata event."""

import hashlib
import hmac
import secrets
import unittest
import uuid
from dataclasses import replace

from personalcontext.ingest.deletion.content_marker import (
    blocks_content,
    content_marker,
)
from personalcontext.ingest.deletion.marker import deletion_marker, matches_marker


class ContentMarkerTests(unittest.TestCase):
    def test_scopes_and_both_identity_paths(self):
        key = bytes(range(32))
        event, other_event, source, other_source = (str(uuid.uuid4()) for _ in range(4))
        content = content_marker(key, event, source, "synthetic-key")
        whole = deletion_marker(key, event, source, "synthetic-key")
        self.assertNotEqual(content, whole)
        event_mac = hmac.digest(key, b"PersonalContext/deletion/event/v1\x00" + uuid.UUID(event).bytes, hashlib.sha256)
        source_mac = hmac.digest(key, b"PersonalContext/deletion/source-key/v1\x00" + uuid.UUID(source).bytes
                                 + b"synthetic-key", hashlib.sha256)
        self.assertEqual(content.event_mac, hmac.digest(
            key, b"PersonalContext/deletion/content-event/v1\x00" + event_mac, hashlib.sha256))
        self.assertEqual(content.source_mac, hmac.digest(
            key, b"PersonalContext/deletion/content-source/v1\x00" + source_mac, hashlib.sha256))
        self.assertFalse(matches_marker(content, key, event, source, "synthetic-key"))
        self.assertTrue(blocks_content(content, key, event, other_source, "other-key"))
        self.assertTrue(blocks_content(content, key, other_event, source, "synthetic-key"))
        self.assertFalse(blocks_content(content, key, other_event, other_source, "other-key"))
        self.assertTrue(blocks_content(whole, key, event, source, "synthetic-key"))
        self.assertEqual(content, content_marker(key, event.upper(), source.upper(), "synthetic-key"))
        for value in (event, source, "synthetic-key", key.hex()):
            self.assertNotIn(value, repr(content))

    def test_invalid_inputs_and_tampering_fail_closed(self):
        key, event, source = secrets.token_bytes(32), str(uuid.uuid4()), str(uuid.uuid4())
        marker = content_marker(key, event, source, "synthetic-key")
        with self.assertRaises(ValueError):
            blocks_content(marker, secrets.token_bytes(32), event, source, "synthetic-key")
        for field in ("event_mac", "source_mac", "integrity_mac"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                blocks_content(replace(marker, **{field: secrets.token_bytes(32)}), key, event, source, "synthetic-key")
        for bad in (None, "", "password=synthetic", "x" * 65):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                content_marker(key, event, source, bad)
