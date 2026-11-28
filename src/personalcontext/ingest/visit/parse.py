"""Bounded JSON batch parsing without retaining malformed input in causes."""

import json

from personalcontext.contracts.ingest_batch import MAX_BATCH_ITEMS

_MAX_BYTES = 1024 * 1024


class InvalidBatch(ValueError):
    """The envelope is malformed or exceeds a transport-independent limit."""


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise InvalidBatch("Invalid batch")
        result[key] = value
    return result


def _constant(_value: str) -> object:
    raise InvalidBatch("Invalid batch")


def parse(raw: object) -> list[object]:
    if type(raw) is not bytes or len(raw) > _MAX_BYTES:
        raw = None
        raise InvalidBatch("Invalid batch")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
    except (UnicodeError, ValueError, RecursionError):
        value = None
    if type(value) is not list or len(value) > MAX_BATCH_ITEMS:
        raw = value = None
        raise InvalidBatch("Invalid batch")
    return value
