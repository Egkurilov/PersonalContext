"""Validate content and find journal-suppressed rows inside a held snapshot."""

import hashlib
import sqlite3

from personalcontext.ingest.deletion.content_marker import _content_identity_macs
from personalcontext.ingest.deletion.marker import _identity_macs
from personalcontext.privacy.sanitizer.text import sanitize_text


def content_removals(connection: sqlite3.Connection, key: bytes, event_macs: set[bytes],
                     source_macs: set[bytes]) -> list[str]:
    rows = connection.execute(
        "SELECT c.event_id,e.source_id,e.source_event_key,c.body,c.body_hash,c.received_at,c.expires_at,"
        "c.policy_version,e.received_at,e.expires_at,e.policy_version,e.consent_scope FROM contents c "
        "LEFT JOIN events e ON e.event_id=c.event_id"
    )
    remove: list[str] = []
    for event, source, source_key, body, digest, received, expiry, version, event_received, event_expiry, event_version, scope in rows:
        normal_event, normal_source = _identity_macs(key, event, source, source_key)
        content_event, content_source = _content_identity_macs(key, event, source, source_key)
        if (normal_event in event_macs or normal_source in source_macs
                or content_event in event_macs or content_source in source_macs):
            remove.append(event)
            continue
        if (not isinstance(body, str) or not body or sanitize_text(body, 16384) != body
                or type(digest) is not bytes or hashlib.sha256(body.encode("utf-8")).digest() != digest
                or any(type(value) is not int for value in (received, expiry, version, event_received, event_expiry, event_version))
                or not 0 <= event_received <= received < expiry <= event_expiry
                or expiry - received > 30 * 86400 or version < 1 or version != event_version
                or scope not in ("text", "ocr")):
            raise ValueError("Content reconciliation unavailable")
    return remove
