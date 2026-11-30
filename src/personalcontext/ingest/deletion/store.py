"""Protected Windows journal storage; no database deletion or application wiring."""

import os
from pathlib import Path

from personalcontext.ingest.deletion.chain import _HEADER, _MAX_RECORDS, _RECORD
from personalcontext.ingest.deletion.chain_vault import (
    new_protected_chain,
    prepare_protected_record,
    read_protected,
    recover_protected,
)
from personalcontext.ingest.deletion.checkpoint import Checkpoint
from personalcontext.ingest.deletion.checkpoint_vault import (
    open_checkpoint,
    seal_checkpoint,
)
from personalcontext.ingest.deletion.key_vault import create_key, marker_from_key
from personalcontext.ingest.deletion.marker import DeletionMarker
from personalcontext.ingest.deletion.store_files import (
    replace_anchor,
    require_single_link,
    write_new,
)
from personalcontext.ingest.deletion.store_guard import protected_store
from personalcontext.network.tls_file_acl import locked_tls_material

_INITIALIZED = b"PCDS\x01"


def _read(path: Path, limit: int) -> bytes:
    with path.open("rb") as source:
        value = source.read(limit + 1)
    if not value or len(value) > limit:
        raise ValueError("Invalid deletion storage")
    return value


def initialize_store(root: Path) -> None:
    """Initialize only a new empty directory; partial initialization is never reset."""
    try:
        with protected_store(root):
            if any(path.name != ".lock" for path in root.iterdir()):
                raise ValueError("Storage already exists")
            write_new(root, ".initialized", _INITIALIZED)
            protected = create_key()
            journal, checkpoint = new_protected_chain(protected)
            write_new(root, "key.dpapi", protected)
            write_new(root, "journal.bin", journal)
            write_new(root, "checkpoint.dpapi", seal_checkpoint(protected, checkpoint))
    except Exception:  # noqa: BLE001 - no filesystem or protected material in errors
        raise ValueError("Deletion storage unavailable") from None


def _load_locked(root: Path, *, expected_generation: str | None = None,
                 persist_recovery: bool = True) -> tuple[bytes, bytes, tuple[DeletionMarker, ...], Checkpoint]:
    key, anchor, journal = root / "key.dpapi", root / "checkpoint.dpapi", root / "journal.bin"
    initialized = root / ".initialized"
    with (locked_tls_material(root, key, anchor), locked_tls_material(root, key, journal),
          locked_tls_material(root, key, initialized)):
        for path in (key, anchor, journal, initialized):
            require_single_link(path)
        if _read(initialized, len(_INITIALIZED)) != _INITIALIZED:
            raise ValueError("Invalid deletion storage")
        protected = _read(key, 8192)
        checkpoint = open_checkpoint(protected, _read(anchor, 8192))
        if expected_generation is not None and checkpoint.generation.hex() != expected_generation:
            raise ValueError("Deletion storage unavailable")
        raw = _read(journal, _HEADER + _MAX_RECORDS * _RECORD)
    _, recovered = recover_protected(protected, raw, checkpoint)
    if recovered != checkpoint and persist_recovery:
        with journal.open("r+b") as output:
            os.fsync(output.fileno())
        replace_anchor(root, seal_checkpoint(protected, recovered))
    return protected, raw, read_protected(protected, raw, recovered), recovered


def load_store(root: Path) -> tuple[tuple[DeletionMarker, ...], Checkpoint]:
    """Load verified markers; callers must apply them before exposing any data."""
    try:
        with protected_store(root):
            _, _, markers, checkpoint = _load_locked(root)
            return markers, checkpoint
    except Exception:  # noqa: BLE001 - no filesystem or protected material in errors
        raise ValueError("Deletion storage unavailable") from None


def append_identity(root: Path, event_id: object, source_id: object, source_key: object) -> Checkpoint:
    """Durably append one marker before advancing the protected checkpoint."""
    try:
        with protected_store(root):
            return _append_locked(root, event_id, source_id, source_key)
    except Exception:  # noqa: BLE001 - no filesystem or protected material in errors
        raise ValueError("Deletion storage unavailable") from None


def _append_locked(root: Path, event_id: object, source_id: object, source_key: object,
                   *, expected_generation: str | None = None) -> Checkpoint:
    """Caller holds protected_store; validate generation before touching the journal."""
    protected, _, _, checkpoint = _load_locked(root, expected_generation=expected_generation)
    return _append_verified_locked(root, protected, checkpoint, event_id, source_id, source_key)


def _append_verified_locked(root: Path, protected: bytes, checkpoint: Checkpoint, event_id: object,
                            source_id: object, source_key: object) -> Checkpoint:
    """Append using a checkpoint verified under the same uninterrupted store lock."""
    marker = marker_from_key(protected, event_id, source_id, source_key)
    return _append_verified_marker(root, protected, checkpoint, marker)


def _append_verified_marker(root: Path, protected: bytes, checkpoint: Checkpoint, marker: DeletionMarker) -> Checkpoint:
    """Append an authenticated marker under the caller's existing store lock."""
    record, updated = prepare_protected_record(protected, checkpoint, marker)
    with (root / "journal.bin").open("ab") as output:
        output.write(record)
        output.flush()
        os.fsync(output.fileno())
    replace_anchor(root, seal_checkpoint(protected, updated))
    return updated
