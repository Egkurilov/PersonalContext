"""Recognize formerly valid numeric-looking DNS rules for owner remediation."""

from dataclasses import replace

from personalcontext.privacy.filters.rules import FilterRules, valid_rules
from personalcontext.privacy.sanitizer.text import sanitize_text
from personalcontext.privacy.url_normalize import _LABEL, _NUMERIC_END


def _legacy_numeric_domain(value: str) -> bool:
    if (not isinstance(value, str) or not value.isascii() or value != value.lower() or len(value) > 253
            or "." not in value or all(char in "0123456789." for char in value)
            or sanitize_text(value, 253, allow_multiline=False) is None):
        return False
    labels = value.split(".")
    return bool(_NUMERIC_END.fullmatch(labels[-1]) and all(_LABEL.fullmatch(label) for label in labels))


def legacy_numeric_rules(rules: FilterRules) -> bool:
    """Permit reading/replacing only formerly valid rules; never authorize them."""
    domains = rules.allowed_domains | rules.denied_domains
    legacy = frozenset(domain for domain in domains if _legacy_numeric_domain(domain))
    if not legacy:
        return False
    cleaned = replace(rules, allowed_domains=rules.allowed_domains - legacy, denied_domains=rules.denied_domains - legacy)
    return valid_rules(cleaned)
