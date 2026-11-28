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


@dataclass(frozen=True)
class DeletionMarker:
    event_mac: bytes = field(repr=False)
    source_mac: bytes = field(repr=False)


def deletion_marker(key: object, event_id: object, source_id: object, source_key: object) -> DeletionMarker:
    """Compute identities from admitted metadata only; never include event content."""
    if (type(key) is not bytes or len(key) != 32 or not isinstance(event_id, str)
            or not isinstance(source_id, str) or _ID.fullmatch(event_id) is None or _ID.fullmatch(source_id) is None
            or not isinstance(source_key, str) or _KEY.fullmatch(source_key) is None
            or sanitize_text(source_key, 64, allow_multiline=False) != source_key):
        raise ValueError("Invalid deletion identity")
    event = hmac.digest(key, _EVENT_DOMAIN + UUID(event_id).bytes, hashlib.sha256)
    source = hmac.digest(key, _SOURCE_DOMAIN + UUID(source_id).bytes + source_key.encode("ascii"), hashlib.sha256)
    return DeletionMarker(event, source)


def matches_marker(marker: object, key: object, event_id: object, source_id: object, source_key: object) -> bool:
    """Reject malformed stored markers; integrity and key provenance are caller responsibilities."""
    if (not isinstance(marker, DeletionMarker) or type(marker.event_mac) is not bytes or len(marker.event_mac) != 32
            or type(marker.source_mac) is not bytes or len(marker.source_mac) != 32):
        raise ValueError("Invalid deletion marker")
    candidate = deletion_marker(key, event_id, source_id, source_key)
    event_matches = hmac.compare_digest(marker.event_mac, candidate.event_mac)
    source_matches = hmac.compare_digest(marker.source_mac, candidate.source_mac)
    return event_matches or source_matches
