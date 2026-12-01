"""User-bound keys for deletion identities, without key persistence."""

import secrets

from personalcontext.ingest.deletion.marker import (
    DeletionMarker,
    deletion_marker,
    matches_marker,
)

_PURPOSE = b"PersonalContext deletion marker key v1"
_DESCRIPTION = "PersonalContext deletion marker key v1"


def create_key() -> bytes:
    """Return a protected new key; this does not create or store a journal."""
    try:
        import win32crypt

        protected = win32crypt.CryptProtectData(secrets.token_bytes(32), _DESCRIPTION, _PURPOSE, None, None, 1)
        if type(protected) is not bytes or not 1 <= len(protected) <= 8192:
            raise ValueError("Invalid protected key")
        return protected
    except Exception:  # noqa: BLE001 - never expose key material or platform details
        raise ValueError("Deletion key unavailable") from None


def _open_key(protected: object) -> bytes:
    if type(protected) is not bytes or not 1 <= len(protected) <= 8192:
        raise ValueError("Deletion key unavailable")
    try:
        import win32crypt

        description, key = win32crypt.CryptUnprotectData(protected, _PURPOSE, None, None, 1)
        if description != _DESCRIPTION or type(key) is not bytes or len(key) != 32:
            raise ValueError("Invalid protected key")
        return key
    except Exception:  # noqa: BLE001 - never expose key material or platform details
        raise ValueError("Deletion key unavailable") from None


def marker_from_key(protected: object, event_id: object, source_id: object, source_key: object) -> DeletionMarker:
    return deletion_marker(_open_key(protected), event_id, source_id, source_key)


def matches_from_key(marker: object, protected: object, event_id: object, source_id: object, source_key: object) -> bool:
    return matches_marker(marker, _open_key(protected), event_id, source_id, source_key)
