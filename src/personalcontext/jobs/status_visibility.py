"""Read-time privacy rules for aggregate event-job status."""

import sqlite3
from dataclasses import dataclass, field

from personalcontext.jobs.event_guard.policy import _payload_allowed
from personalcontext.privacy.filters.rules import valid_rules
from personalcontext.privacy.filters.store import load_filters
from personalcontext.privacy.policy_store import load_policy
from personalcontext.privacy.sanitizer.rules import SanitizerContext

_SOURCE_KIND = {"web_visit": "browser", "web_active": "browser", "app_active": "windows",
                "idle": "windows", "lock": "windows"}


@dataclass(frozen=True)
class Visibility:
    denied_sources: frozenset[str] = field(repr=False)
    context: SanitizerContext = field(repr=False)

    def allows(self, source: object, kind: object, source_kind: object, payload: object) -> bool:
        if (not isinstance(source, str) or source in self.denied_sources or not isinstance(kind, str)
                or _SOURCE_KIND.get(kind) != source_kind or not isinstance(payload, str)):
            return False
        if kind in ("idle", "lock") and (self.context.denied_domains or self.context.denied_apps):
            return False  # State events do not prove which excluded app or site was foreground.
        return _payload_allowed(kind, payload, self.context)


def load_visibility(connection: sqlite3.Connection) -> Visibility:
    policy, rules = load_policy(connection), load_filters(connection)
    if policy is None or not valid_rules(rules):
        raise RuntimeError("Job status privacy unavailable")
    assert rules is not None
    context = SanitizerContext(rules.allowed_domains, rules.denied_domains, rules.allowed_apps, rules.denied_apps,
                               private=False, sensitivity="ordinary")
    return Visibility(policy.denied_sources, context)
