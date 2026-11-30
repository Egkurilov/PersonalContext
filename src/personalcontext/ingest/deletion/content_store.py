"""Append content-only markers to the existing protected journal."""

import re
from pathlib import Path

from personalcontext.ingest.deletion.checkpoint import Checkpoint
from personalcontext.ingest.deletion.content_marker import content_marker
from personalcontext.ingest.deletion.key_vault import _open_key
from personalcontext.ingest.deletion.store import _append_verified_marker, _load_locked
from personalcontext.ingest.deletion.store_guard import protected_store


def append_content_identity(root: Path, event_id: object, source_id: object, source_key: object, *,
                            expected_generation: str) -> Checkpoint:
    """Caller must supply the authenticated binding and coordinate visibility."""
    try:
        if not isinstance(expected_generation, str) or re.fullmatch(r"[0-9a-f]{32}", expected_generation) is None:
            raise ValueError("Invalid generation")
        with protected_store(root):
            protected, _, _, checkpoint = _load_locked(root, expected_generation=expected_generation)
            marker = content_marker(_open_key(protected), event_id, source_id, source_key)
            return _append_verified_marker(root, protected, checkpoint, marker)
    except Exception:  # noqa: BLE001 - never expose filesystem or protected material
        raise ValueError("Deletion storage unavailable") from None
