"""Synthetic title normalization and rejection at the web privacy boundary."""

import unittest

from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.privacy.sanitizer.web import sanitize_web


class Title(str):
    pass


class WebTitleTests(unittest.TestCase):
    def test_normalization_and_fail_closed_titles(self):
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}),
                                   private=False, sensitivity="ordinary")
        url = "https://example.org/article"
        for value, expected in ((None, None), ("Синтетика &amp; пример", "Синтетика & пример"),
                                (Title("Синтетика &amp; пример"), "Синтетика & пример"),
                                ("", "")):
            with self.subTest(value=value):
                result = sanitize_web({"url": url, "title": value}, context)
                self.assertIsNotNone(result)
                self.assertEqual(result.title, expected)
        for value in ("пароль: синтетика", "synthetic%0Asecond", "x" * 513, 7):
            with self.subTest(value_type=type(value).__name__):
                self.assertIsNone(sanitize_web({"url": url, "title": value}, context))
