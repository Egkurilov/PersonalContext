"""Keyed, domain-separated identities for future deletion reconciliation."""

import hashlib
import hmac
import re
from dataclasses import dataclass, field
from uuid import UUID

from personalcontext.privacy.sanitizer.text import sanitize_text

_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[47][0-9a-fA-F]{3}-[89aAbB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}\Z")
_KEY = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_EVENT_DOMAIN = b"PersonalContext/deletion/event/v1\x00"
_SOURCE_DOMAIN = b"PersonalContext/deletion/source-key/v1\x00"
_MARKER_DOMAIN = b"PersonalContext/deletion/marker-integrity/v1\x00"


@dataclass(frozen=True)
class DeletionMarker:
    event_mac: bytes = field(repr=False)
    source_mac: bytes = field(repr=False)
    integrity_mac: bytes = field(repr=False)


def _validate_identity(key: object, event_id: object, source_id: object, source_key: object) -> None:
    """Validate each identity before matching an authenticated marker."""
    if (type(key) is not bytes or len(key) != 32 or not isinstance(event_id, str)
            or not isinstance(source_id, str) or _ID.fullmatch(event_id) is None or _ID.fullmatch(source_id) is None
            or not isinstance(source_key, str) or _KEY.fullmatch(source_key) is None
            or sanitize_text(source_key, 64, allow_multiline=False) != source_key):
        raise ValueError("Invalid deletion identity")


def _identity_parts(key: object, event_id: object, source_id: object, source_key: object) -> tuple[bytes, bytes, bytes]:
    """Validate and encode each identity without computing a marker."""
    _validate_identity(key, event_id, source_id, source_key)
    assert isinstance(event_id, str) and isinstance(source_id, str) and isinstance(source_key, str)
    return UUID(event_id).bytes, UUID(source_id).bytes, source_key.encode("ascii")


def _identity_macs(key: object, event_id: object, source_id: object, source_key: object) -> tuple[bytes, bytes]:
    """Compute validated lookup identities; these are not authenticated markers."""
    event_id_bytes, source_id_bytes, source_key_bytes = _identity_parts(key, event_id, source_id, source_key)
    assert isinstance(key, bytes)
    event = hmac.digest(key, _EVENT_DOMAIN + event_id_bytes, hashlib.sha256)
    source = hmac.digest(key, _SOURCE_DOMAIN + source_id_bytes + source_key_bytes, hashlib.sha256)
    return event, source


def deletion_marker(key: object, event_id: object, source_id: object, source_key: object) -> DeletionMarker:
    """Compute identities from admitted metadata only; never include event content."""
    event, source = _identity_macs(key, event_id, source_id, source_key)
    assert isinstance(key, bytes)
    integrity = hmac.digest(key, _MARKER_DOMAIN + event + source, hashlib.sha256)
    return DeletionMarker(event, source, integrity)


def verify_marker(marker: object, key: object) -> bool:
    """Authenticate a marker before treating it as deletion state."""
    if (type(key) is not bytes or len(key) != 32 or not isinstance(marker, DeletionMarker)
            or type(marker.event_mac) is not bytes or len(marker.event_mac) != 32
            or type(marker.source_mac) is not bytes or len(marker.source_mac) != 32
            or type(marker.integrity_mac) is not bytes or len(marker.integrity_mac) != 32):
        raise ValueError("Invalid deletion marker")
    expected = hmac.digest(key, _MARKER_DOMAIN + marker.event_mac + marker.source_mac, hashlib.sha256)
    if not hmac.compare_digest(marker.integrity_mac, expected):
        raise ValueError("Invalid deletion marker")
    return True


def matches_marker(marker: object, key: object, event_id: object, source_id: object, source_key: object) -> bool:
    """Reject modified markers or wrong keys; journal completeness is a caller responsibility."""
    verify_marker(marker, key)
    assert isinstance(marker, DeletionMarker)
    candidate = deletion_marker(key, event_id, source_id, source_key)
    event_matches = hmac.compare_digest(marker.event_mac, candidate.event_mac)
    source_matches = hmac.compare_digest(marker.source_mac, candidate.source_mac)
    return event_matches or source_matches
