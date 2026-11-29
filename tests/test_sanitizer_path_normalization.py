"""Unicode and entity normalization must not introduce unsafe path structure."""

import unittest
from urllib.parse import quote

from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.privacy.sanitizer.web import sanitize_web


class PathNormalizationTests(unittest.TestCase):
    def test_nested_entities_cannot_hide_sensitive_paths_or_structure(self):
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}),
                                   private=False, sensitivity="ordinary")
        paths = ("/&#38;#108;ogin", "/&#38;#46;&#38;#46;/article",
                 "/a&#38;#47;&#38;#47;b", "/&#38;#38;#108;ogin")
        for path in paths:
            with self.subTest(path=path):
                url = "https://example.org" + quote(path, safe="/")
                self.assertIsNone(sanitize_web({"url": url}, context))

    def test_normalized_traversal_and_separators_are_rejected(self):
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}),
                                   private=False, sensitivity="ordinary")
        for path in ("/．/article", "/．．/article", "/a／／article",
                     "/%EF%BC%8E%EF%BC%8E/article", "/%26%2346%3B%26%2346%3B/article",
                     "/a＼article", "/a/%26%2337%3B2e%26%2337%3B2e/article"):
            with self.subTest(path=path):
                self.assertIsNone(sanitize_web({"url": "https://example.org" + path}, context))

    def test_safe_unicode_path_remains_available(self):
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}),
                                   private=False, sensitivity="ordinary")
        result = sanitize_web({"url": "https://example.org/статья"}, context)
        self.assertIsNotNone(result)
        self.assertEqual(result.url, "https://example.org/%D1%81%D1%82%D0%B0%D1%82%D1%8C%D1%8F")


if __name__ == "__main__":
    unittest.main()
