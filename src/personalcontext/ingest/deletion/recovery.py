"""Validate a journal suffix written before its checkpoint was persisted."""

import hmac

from personalcontext.ingest.deletion.chain import (
    _HEADER,
    _MAX_RECORDS,
    _RECORD,
    _check_key,
    _next,
    read_chain,
)
from personalcontext.ingest.deletion.checkpoint import Checkpoint, make_checkpoint
from personalcontext.ingest.deletion.marker import DeletionMarker, verify_marker


def recover_extension(key: object, raw: object, trusted: object) -> tuple[tuple[DeletionMarker, ...], Checkpoint]:
    """Return only a complete authenticated extension of the anchored prefix."""
    secret = _check_key(key)
    if (type(raw) is not bytes or len(raw) < _HEADER or (len(raw) - _HEADER) % _RECORD
            or len(raw) > _HEADER + _MAX_RECORDS * _RECORD or not isinstance(trusted, Checkpoint)
            or type(trusted.count) is not int or not 0 <= trusted.count <= _MAX_RECORDS):
        raise ValueError("Invalid deletion journal")
    count = (len(raw) - _HEADER) // _RECORD
    if count < trusted.count:
        raise ValueError("Invalid deletion journal")
    read_chain(secret, raw[:_HEADER + trusted.count * _RECORD], trusted)
    head = trusted.head
    suffix: list[DeletionMarker] = []
    for index in range(trusted.count, count):
        record = raw[_HEADER + index * _RECORD:_HEADER + (index + 1) * _RECORD]
        body, tag = record[:96], record[96:]
        marker = DeletionMarker(body[:32], body[32:64], body[64:])
        verify_marker(marker, secret)
        head = _next(secret, trusted.generation, head, index + 1, body)
        if not hmac.compare_digest(head, tag):
            raise ValueError("Invalid deletion journal")
        suffix.append(marker)
    return tuple(suffix), make_checkpoint(secret, trusted.generation, count, head)
