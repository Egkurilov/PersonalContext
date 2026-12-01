"""Content markers survive a protected synthetic journal reopen."""

import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from personalcontext.ingest.deletion.content_marker import blocks_content
from personalcontext.ingest.deletion.content_store import append_content_identity
from personalcontext.ingest.deletion.key_vault import _open_key
from personalcontext.ingest.deletion.marker import matches_marker
from personalcontext.ingest.deletion.store import (
    _load_locked,
    append_identity,
    initialize_store,
    load_store,
)
from personalcontext.ingest.deletion.store_guard import protected_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class ContentMarkerStoreTests(unittest.TestCase):
    def test_append_reopen_and_scope_separation(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            event, source, other = (str(uuid.uuid4()) for _ in range(3))
            generation = load_store(root)[1].generation.hex()
            for wrong in ("0" * 32, "", "G" * 32, None):
                with self.subTest(generation=wrong), self.assertRaises(ValueError):
                    append_content_identity(root, event, source, "synthetic-key", expected_generation=wrong)
            self.assertEqual(append_content_identity(root, event, source, "synthetic-key",
                                                     expected_generation=generation).count, 1)
            self.assertEqual(append_identity(root, other, source, "other-key").count, 2)
            with self.assertRaises(ValueError):
                append_content_identity(root, event, source, "password=synthetic", expected_generation=generation)
            with protected_store(root):
                protected, raw, markers, checkpoint = _load_locked(root)
                key = _open_key(protected)
            self.assertEqual(checkpoint.count, 2)
            self.assertEqual(len(markers), 2)
            for value in (event, source, "synthetic-key", "password=synthetic"):
                self.assertNotIn(value.encode(), raw)
            self.assertFalse(matches_marker(markers[0], key, event, source, "synthetic-key"))
            self.assertTrue(blocks_content(markers[0], key, event, source, "synthetic-key"))
            self.assertTrue(matches_marker(markers[1], key, other, source, "other-key"))
            self.assertTrue(blocks_content(markers[1], key, other, source, "other-key"))

    def test_interrupted_checkpoint_recovers_content_marker(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            event, source = str(uuid.uuid4()), str(uuid.uuid4())
            generation = load_store(root)[1].generation.hex()
            with (patch("personalcontext.ingest.deletion.store.replace_anchor", side_effect=OSError("synthetic")),
                  self.assertRaises(ValueError)):
                append_content_identity(root, event, source, "synthetic-key", expected_generation=generation)
            with protected_store(root):
                protected, _, markers, checkpoint = _load_locked(root)
                key = _open_key(protected)
            self.assertEqual(checkpoint.count, 1)
            self.assertTrue(blocks_content(markers[0], key, event, source, "synthetic-key"))
            self.assertFalse(matches_marker(markers[0], key, event, source, "synthetic-key"))
