"""Identity-only validation must reject exactly the same synthetic inputs as MAC creation."""

import random
import string
import unittest
import uuid

from personalcontext.ingest.deletion.marker import _identity_macs, _validate_identity


class IdentityValidationTests(unittest.TestCase):
    def test_validation_matches_marker_identity_checks(self):
        rng = random.Random(42)
        key, event, source = bytes(range(32)), str(uuid.uuid4()), str(uuid.uuid4())
        keys = ["synthetic", "bad/key", "password=synthetic", "x" * 65, "12345678", "", "слово"]
        keys += ["".join(rng.choices(string.ascii_letters + string.digits + "_-./@", k=rng.randrange(0, 70)))
                 for _ in range(1000)]
        cases = [(key, event, source, item) for item in keys]
        cases += [(bad, event, source, "synthetic") for bad in (None, b"", b"x" * 31, b"x" * 33)]
        cases += [(key, bad, source, "synthetic") for bad in (None, "", "invalid", "00000000-0000-1000-8000-000000000000")]
        cases += [(key, event, bad, "synthetic") for bad in (None, "", "invalid", "00000000-0000-1000-8000-000000000000")]
        for case in cases:
            with self.subTest(case_type=tuple(type(value).__name__ for value in case)):
                try:
                    _identity_macs(*case)
                except (ValueError, TypeError, UnicodeError):
                    with self.assertRaises((ValueError, TypeError, UnicodeError)):
                        _validate_identity(*case)
                else:
                    self.assertIsNone(_validate_identity(*case))
