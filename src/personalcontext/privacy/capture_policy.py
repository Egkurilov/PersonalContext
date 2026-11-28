"""Fail-closed policy decision primitive; not an ingestion or consent API."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime

_SCOPES = frozenset({"metadata", "text", "ocr"})
_INVALID_SOURCE = re.compile(r"[\s\x00-\x1f\x7f]")


@dataclass(frozen=True)
class CapturePolicy:
    version: int = 1
    issued_at: datetime | None = None
    expires_at: datetime | None = None
    paused: bool = True
    allowed_sources: frozenset[str] = frozenset()
    denied_sources: frozenset[str] = frozenset()
    grants: frozenset[tuple[str, str]] = frozenset()


@dataclass(frozen=True)
class CaptureRequest:
    source: str
    scope: str
    policy_version: int
    private: bool | None
    sensitivity: str | None


def _valid_source(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 128 and _INVALID_SOURCE.search(value) is None


def _aware(value: object) -> bool:
    return isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None


def _valid_grant(value: object) -> bool:
    return (isinstance(value, tuple) and len(value) == 2 and _valid_source(value[0])
            and isinstance(value[1], str) and value[1] in _SCOPES)


def allows_capture(policy: CapturePolicy, request: CaptureRequest, now: datetime) -> bool:
    """Check a known classification and explicit source/scope grant; unknowns deny."""
    if not isinstance(policy, CapturePolicy) or not isinstance(request, CaptureRequest):
        return False
    if (type(policy.version) is not int or policy.version < 1
            or type(request.policy_version) is not int or request.policy_version != policy.version
            or policy.paused is not False or request.private is not False
            or request.sensitivity != "ordinary" or not _valid_source(request.source)
            or not isinstance(request.scope, str)):
        return False
    if (not isinstance(policy.allowed_sources, frozenset) or not isinstance(policy.denied_sources, frozenset)
            or not isinstance(policy.grants, frozenset) or not all(map(_valid_source, policy.allowed_sources))
            or not all(map(_valid_source, policy.denied_sources)) or not all(map(_valid_grant, policy.grants))
            or request.scope not in _SCOPES or (request.source, request.scope) not in policy.grants
            or request.source not in policy.allowed_sources or request.source in policy.denied_sources):
        return False
    try:
        if not (_aware(now) and _aware(policy.issued_at) and _aware(policy.expires_at)):
            return False
        assert policy.issued_at is not None and policy.expires_at is not None
        return policy.issued_at.astimezone(UTC) <= now.astimezone(UTC) < policy.expires_at.astimezone(UTC)
    except (TypeError, ValueError, OverflowError):
        return False
