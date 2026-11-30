"""The common domain path must agree with the original complete validation."""

import ipaddress
import random
import unittest
from urllib.parse import urlsplit

from personalcontext.privacy.sanitizer.rules import _domain
from personalcontext.privacy.sanitizer.text import sanitize_text
from personalcontext.privacy.url_normalize import normalize_url


def reference(value: object) -> bool:
    if (not isinstance(value, str) or not value or len(value) > 253 or value != value.lower()
            or sanitize_text(value, 253, allow_multiline=False) is None):
        return False
    try:
        parts = urlsplit(normalize_url("https://" + value + "/"))
        if parts.hostname != value or parts.netloc != value or "." not in value:
            return False
        try:
            ipaddress.ip_address(value)
            return False
        except ValueError:
            return True
    except ValueError:
        return False


class DomainEquivalenceTests(unittest.TestCase):
    def test_domain_validation_matches_original(self):
        rng = random.Random(13579)
        alphabet = "abcdefghijklmnopqrstuvwxyz0123456789-.%_ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        cases = [None, "", "example.org", "private.example", "localhost", "a." + "b" * 63,
                 "a." + "b" * 64, ".".join(["a" * 63] * 4), "127.0.0.1", "xn--e1afmkfd.xn--p1ai",
                 "EXAMPLE.org", "example.org.", "a..b", "bank.example", "a.123", "a.0xface"]
        cases += [".".join("".join(rng.choices("abcdefghijklmnopqrstuvwxyz", k=rng.randint(1, 63)))
                           for _ in range(rng.randint(2, 5))) for _ in range(500)]
        cases += ["".join(rng.choices(alphabet, k=rng.randint(1, 90))) for _ in range(500)]
        for value in cases:
            with self.subTest(value=value):
                self.assertEqual(_domain(value), reference(value))
