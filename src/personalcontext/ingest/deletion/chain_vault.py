"""Use DPAPI-protected keys with the in-memory deletion journal chain."""

from personalcontext.ingest.deletion.chain import (
    append_marker,
    new_chain,
    prepare_record,
    read_chain,
)
from personalcontext.ingest.deletion.checkpoint import Checkpoint
from personalcontext.ingest.deletion.key_vault import _open_key
from personalcontext.ingest.deletion.marker import DeletionMarker
from personalcontext.ingest.deletion.recovery import recover_extension


def new_protected_chain(protected: object) -> tuple[bytes, Checkpoint]:
    return new_chain(_open_key(protected))


def read_protected(protected: object, raw: object, trusted: object) -> tuple[DeletionMarker, ...]:
    return read_chain(_open_key(protected), raw, trusted)


def append_protected(protected: object, raw: object, trusted: object, marker: object) -> tuple[bytes, Checkpoint]:
    return append_marker(_open_key(protected), raw, trusted, marker)


def prepare_protected_record(protected: object, trusted: object, marker: object) -> tuple[bytes, Checkpoint]:
    return prepare_record(_open_key(protected), trusted, marker)


def recover_protected(protected: object, raw: object, trusted: object) -> tuple[tuple[DeletionMarker, ...], Checkpoint]:
    return recover_extension(_open_key(protected), raw, trusted)
