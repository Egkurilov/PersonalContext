"""Read small protected files without allocating their maximum allowed size."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from personalcontext.ingest.deletion.store import _read


class TrackedReader:
    def __init__(self, source):
        self.source = source
        self.requests = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.source.close()

    def fileno(self):
        return self.source.fileno()

    def read(self, size=-1):
        self.requests.append(size)
        return self.source.read(size)


class BoundedJournalReadTests(unittest.TestCase):
    def test_small_file_with_large_limit_uses_bounded_read(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic"
            path.write_bytes(b"synthetic-journal")
            source = TrackedReader(path.open("rb"))
            with patch.object(Path, "open", return_value=source):
                self.assertEqual(_read(path, 128_000_000), b"synthetic-journal")
            self.assertTrue(source.requests)
            self.assertLessEqual(max(source.requests), 65536)

    def test_empty_and_oversized_files_fail_and_exact_limit_succeeds(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic"
            for value, limit, expected in ((b"", 4, None), (b"abcd", 4, b"abcd"), (b"abcde", 4, None)):
                path.write_bytes(value)
                if expected is None:
                    with self.assertRaises(ValueError):
                        _read(path, limit)
                else:
                    self.assertEqual(_read(path, limit), expected)

    def test_inconsistent_observed_size_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic"
            path.write_bytes(b"abcd")
            for size in (2, 6):
                with (self.subTest(size=size), patch("personalcontext.ingest.deletion.store.os.fstat",
                                                    return_value=SimpleNamespace(st_size=size)),
                      self.assertRaises(ValueError)):
                    _read(path, 8)

    def test_multi_megabyte_journal_at_limit_is_accepted(self):
        value = b"synthetic" * 400_000
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic"
            path.write_bytes(value)
            self.assertEqual(_read(path, len(value)), value)
            with self.assertRaises(ValueError):
                _read(path, len(value) - 1)
