"""Synthetic equivalence checks for the ASCII-only sanitizer fast path."""

import random
import re
import string
import unittest
from unittest.mock import patch

from personalcontext.privacy.sanitizer import text


class SanitizerAsciiEquivalenceTests(unittest.TestCase):
    def test_key_fast_path_matches_original_sanitization(self):
        self.assertIsNotNone(text._SIMPLE_KEY)
        randomizer = random.Random(42)
        alphabet = string.ascii_letters + string.digits + "_-"
        samples = ["", "password", "synthetic-key", "12345678", "1-2-3-4-5-6-7-8",
                   "a" * 31, "a" * 32, "a" * 64, "a" * 65]
        samples += ["".join(randomizer.choices(alphabet, k=randomizer.randrange(0, 66))) for _ in range(5000)]
        for limit in (1, 16, 31, 32, 64):
            actual = [text.sanitize_text(value, limit, allow_multiline=False) for value in samples]
            with patch.object(text, "_SIMPLE_KEY", re.compile(r"(?!)")):
                expected = [text.sanitize_text(value, limit, allow_multiline=False) for value in samples]
            self.assertEqual(actual, expected)

    def test_non_ascii_and_escaped_text_uses_regular_rules(self):
        for value in ("пароль", "example.org", "a%2fb", "&amp;", "safe\ntext", "𝒂", "", "a" * 65):
            with self.subTest(value=value):
                actual = text.sanitize_text(value, 64, allow_multiline=False)
                with patch.object(text, "_SIMPLE_KEY", re.compile(r"(?!)")):
                    self.assertEqual(actual, text.sanitize_text(value, 64, allow_multiline=False))
