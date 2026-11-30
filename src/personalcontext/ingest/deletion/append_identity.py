"""Append an identity against a checkpoint already verified under the store lock."""

from pathlib import Path

from personalcontext.ingest.deletion.checkpoint import Checkpoint
from personalcontext.ingest.deletion.key_vault import marker_from_key


def _append_verified_locked(root: Path, protected: bytes, checkpoint: Checkpoint, event_id: object,
                            source_id: object, source_key: object) -> Checkpoint:
    from personalcontext.ingest.deletion.store import _append_verified_marker

    marker = marker_from_key(protected, event_id, source_id, source_key)
    return _append_verified_marker(root, protected, checkpoint, marker)
