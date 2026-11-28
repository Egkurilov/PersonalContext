"""Authenticate deletion-marker sequences against a separately trusted checkpoint."""

import hashlib
import hmac
import secrets

from personalcontext.ingest.deletion.checkpoint import (
    MAX_RECORDS,
    Checkpoint,
    make_checkpoint,
    verify_checkpoint,
)
from personalcontext.ingest.deletion.marker import DeletionMarker, verify_marker

_MAGIC = b"PCDJ\x01"
_HEADER = len(_MAGIC) + 16
_RECORD = 128
_MAX_RECORDS = MAX_RECORDS
_GENESIS_DOMAIN = b"PersonalContext/deletion/genesis/v1\x00"
_CHAIN_DOMAIN = b"PersonalContext/deletion/chain/v1\x00"


def _check_key(key: object) -> bytes:
    if type(key) is not bytes or len(key) != 32:
        raise ValueError("Invalid deletion journal")
    return key


def _genesis(key: bytes, generation: bytes) -> bytes:
    return hmac.digest(key, _GENESIS_DOMAIN + generation, hashlib.sha256)


def _next(key: bytes, generation: bytes, previous: bytes, index: int, marker: bytes) -> bytes:
    return hmac.digest(key, _CHAIN_DOMAIN + generation + previous + index.to_bytes(8, "big") + marker, hashlib.sha256)


def new_chain(key: object) -> tuple[bytes, Checkpoint]:
    """Create a new in-memory generation; the caller must durably anchor its checkpoint."""
    secret = _check_key(key)
    generation = secrets.token_bytes(16)
    return _MAGIC + generation, make_checkpoint(secret, generation, 0, _genesis(secret, generation))


def read_chain(key: object, raw: object, trusted: object) -> tuple[DeletionMarker, ...]:
    """Require the latest independently trusted checkpoint; never infer one from raw bytes."""
    secret = _check_key(key)
    verify_checkpoint(secret, trusted)
    if (type(raw) is not bytes or len(raw) < _HEADER or (len(raw) - _HEADER) % _RECORD
            or len(raw) > _HEADER + _MAX_RECORDS * _RECORD or not raw.startswith(_MAGIC)):
        raise ValueError("Invalid deletion journal")
    assert isinstance(trusted, Checkpoint)
    generation, count = raw[len(_MAGIC):_HEADER], (len(raw) - _HEADER) // _RECORD
    if not hmac.compare_digest(generation, trusted.generation) or count != trusted.count:
        raise ValueError("Invalid deletion journal")
    head = _genesis(secret, generation)
    markers: list[DeletionMarker] = []
    for index in range(count):
        record = raw[_HEADER + index * _RECORD:_HEADER + (index + 1) * _RECORD]
        body, tag = record[:96], record[96:]
        marker = DeletionMarker(body[:32], body[32:64], body[64:])
        verify_marker(marker, secret)
        head = _next(secret, generation, head, index + 1, body)
        if not hmac.compare_digest(head, tag):
            raise ValueError("Invalid deletion journal")
        markers.append(marker)
    if not hmac.compare_digest(head, trusted.head):
        raise ValueError("Invalid deletion journal")
    return tuple(markers)


def append_marker(key: object, raw: object, trusted: object, marker: object) -> tuple[bytes, Checkpoint]:
    secret = _check_key(key)
    read_chain(secret, raw, trusted)
    record, checkpoint = prepare_record(secret, trusted, marker)
    assert isinstance(raw, bytes)
    return raw + record, checkpoint


def prepare_record(key: object, trusted: object, marker: object) -> tuple[bytes, Checkpoint]:
    """Prepare a record from an authenticated, independently current checkpoint."""
    secret = _check_key(key)
    verify_checkpoint(secret, trusted)
    verify_marker(marker, secret)
    assert isinstance(trusted, Checkpoint) and isinstance(marker, DeletionMarker)
    if trusted.count >= _MAX_RECORDS:
        raise ValueError("Invalid deletion journal")
    body = marker.event_mac + marker.source_mac + marker.integrity_mac
    head = _next(secret, trusted.generation, trusted.head, trusted.count + 1, body)
    return body + head, make_checkpoint(secret, trusted.generation, trusted.count + 1, head)
