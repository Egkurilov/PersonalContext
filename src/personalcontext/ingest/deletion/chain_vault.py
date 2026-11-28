"""Use DPAPI-protected keys with the in-memory deletion journal chain."""

from personalcontext.ingest.deletion.chain import (
    Checkpoint,
    append_marker,
    new_chain,
    read_chain,
)
from personalcontext.ingest.deletion.key_vault import _open_key
from personalcontext.ingest.deletion.marker import DeletionMarker
from personalcontext.ingest.deletion.recovery import recover_extension


def new_protected_chain(protected: object) -> tuple[bytes, Checkpoint]:
    return new_chain(_open_key(protected))


def read_protected(protected: object, raw: object, trusted: object) -> tuple[DeletionMarker, ...]:
    return read_chain(_open_key(protected), raw, trusted)


def append_protected(protected: object, raw: object, trusted: object, marker: object) -> tuple[bytes, Checkpoint]:
    return append_marker(_open_key(protected), raw, trusted, marker)


def recover_protected(protected: object, raw: object, trusted: object) -> tuple[tuple[DeletionMarker, ...], Checkpoint]:
    return recover_extension(_open_key(protected), raw, trusted)
