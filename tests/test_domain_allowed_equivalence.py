"""Domain checks retain the same decisions for synthetic hostnames."""

import random
import unittest

from personalcontext.privacy.sanitizer.rules import (
    _BLOCKED_LABELS,
    SanitizerContext,
    _domain,
    domain_allowed,
)


def reference(host, context):
    if host not in context.allowed_domains or not _domain(host):
        return False
    if any(host == denied or host.endswith("." + denied) for denied in context.denied_domains):
        return False
    try:
        labels = (label.encode("ascii").decode("idna").casefold() for label in host.split("."))
        return not any(label in _BLOCKED_LABELS or label.startswith(("bank", "банк")) for label in labels)
    except UnicodeError:
        return False


class DomainAllowedEquivalenceTests(unittest.TestCase):
    def test_denies_sensitive_labels_and_keeps_idna_and_subclass_checks(self):
        class Text(str):
            pass

        idna_mail = "почта".encode("idna").decode("ascii") + ".example"
        for value in ("bank.example", "foo.mail.example", "auth.example", "xn--80asehdb.example", idna_mail,
                      "www.example.org", "example1.org", "example-domain.org", "example.org"):
            for host in (value, Text(value)):
                for denied in (frozenset(), frozenset({"example.org"})):
                    with self.subTest(host=host, denied=denied):
                        context = SanitizerContext(allowed_domains=frozenset({host}), denied_domains=denied,
                                                   private=False, sensitivity="ordinary")
                        self.assertEqual(domain_allowed(host, context), reference(host, context))
        for host in ("bank.example", "foo.mail.example", "auth.example", idna_mail):
            context = SanitizerContext(allowed_domains=frozenset({host}), private=False, sensitivity="ordinary")
            self.assertFalse(domain_allowed(host, context))

    def test_synthetic_hosts_match_full_idna_path(self):
        rng = random.Random(217)
        labels = ["auth", "bank", "banking", "bankrupt", "mail", "example", "org", "a" * 63,
                  "xn--80asehdb", "foo-bar", "example1", "127", "", "x" * 32]
        for _ in range(5000):
            if rng.randrange(3):
                labels.append("".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(rng.randrange(1, 20))))
            host = ".".join(rng.choices(labels, k=rng.randrange(1, 5)))
            denied = frozenset({rng.choice((host, ".".join(host.split(".")[-2:]), "unrelated.org"))})
            context = SanitizerContext(allowed_domains=frozenset({host}), denied_domains=denied,
                                       private=False, sensitivity="ordinary")
            self.assertEqual(domain_allowed(host, context), reference(host, context))
