"""Domain-separated content suppression without suppressing metadata events."""

import hashlib
import hmac

from personalcontext.ingest.deletion.marker import (
    _MARKER_DOMAIN,
    DeletionMarker,
    _identity_macs,
    deletion_marker,
    verify_marker,
)

_EVENT = b"PersonalContext/deletion/content-event/v1\x00"
_SOURCE = b"PersonalContext/deletion/content-source/v1\x00"


def _content_identity_macs(key: object, event_id: object, source_id: object, source_key: object) -> tuple[bytes, bytes]:
    event, source = _identity_macs(key, event_id, source_id, source_key)
    assert isinstance(key, bytes)
    content_event = hmac.digest(key, _EVENT + event, hashlib.sha256)
    content_source = hmac.digest(key, _SOURCE + source, hashlib.sha256)
    return content_event, content_source


def content_marker(key: object, event_id: object, source_id: object, source_key: object) -> DeletionMarker:
    content_event, content_source = _content_identity_macs(key, event_id, source_id, source_key)
    assert isinstance(key, bytes)
    integrity = hmac.digest(key, _MARKER_DOMAIN + content_event + content_source, hashlib.sha256)
    return DeletionMarker(content_event, content_source, integrity)


def blocks_content(marker: object, key: object, event_id: object, source_id: object, source_key: object) -> bool:
    """Both a full-event marker and a content-only marker suppress content."""
    verify_marker(marker, key)
    assert isinstance(marker, DeletionMarker)
    found = False
    for candidate in (content_marker(key, event_id, source_id, source_key),
                      deletion_marker(key, event_id, source_id, source_key)):
        found |= hmac.compare_digest(marker.event_mac, candidate.event_mac)
        found |= hmac.compare_digest(marker.source_mac, candidate.source_mac)
    return found
