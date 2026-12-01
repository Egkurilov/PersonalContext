"""Synthetic differential checks for the lowercase dotted-text fast path."""

import random
import re
import unittest
from unittest.mock import patch

from personalcontext.privacy.sanitizer import text


class PlainDomainTextTests(unittest.TestCase):
    def test_dotted_ascii_matches_full_sanitizer(self):
        rng = random.Random(2026)
        samples = ["", ".", "example.org", "a" * 31 + ".org", "a" * 32 + ".org",
                   ".".join(["abcdefgh"] * 3), ".".join(["abcdefg"] * 3), "private.key"]
        samples += [".".join("".join(rng.choices("abcdefghijklmnopqrstuvwxyz", k=rng.randrange(1, 50)))
                             for _ in range(rng.randrange(1, 6))) for _ in range(5000)]
        for limit in (16, 64, 253):
            actual = [text.sanitize_text(value, limit, allow_multiline=False) for value in samples]
            with patch.object(text, "_SIMPLE_DOTTED", re.compile(r"(?!)")):
                expected = [text.sanitize_text(value, limit, allow_multiline=False) for value in samples]
            self.assertEqual(actual, expected)

    def test_escaped_unicode_and_mixed_case_keep_full_checks(self):
        for value in ("example%2eorg", "example&amp;org", "Example.org", "пример.рф", "x.y\n", "user@example.org"):
            with self.subTest(value=value):
                actual = text.sanitize_text(value, 253, allow_multiline=False)
                with patch.object(text, "_SIMPLE_DOTTED", re.compile(r"(?!)")):
                    self.assertEqual(actual, text.sanitize_text(value, 253, allow_multiline=False))
