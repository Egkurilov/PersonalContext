"""Hold authenticated deletion state across a guarded capture transaction."""

import hmac
import sqlite3
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

from personalcontext.ingest.deletion.binding import _BINDING, _GENERATION
from personalcontext.ingest.deletion.capacity import available_slots
from personalcontext.ingest.deletion.checkpoint import Checkpoint
from personalcontext.ingest.deletion.key_vault import _open_key
from personalcontext.ingest.deletion.marker import _identity_macs, _validate_identity
from personalcontext.ingest.deletion.store import _load_locked
from personalcontext.ingest.deletion.store_guard import protected_store
from personalcontext.ingest.deletion.view import DeletionView
from personalcontext.ingest.ledger.record import Event
from personalcontext.privacy.runtime.latch import CaptureLatch


class DeletionGate:
    def __init__(self, root: Path, latch: CaptureLatch) -> None:
        self.root, self.latch = root, latch
        self._key: bytes | None = None
        self._events: frozenset[bytes] = frozenset()
        self._sources: frozenset[bytes] = frozenset()
        self._generation: str | None = None
        self._checkpoint: Checkpoint | None = None

    @contextmanager
    def hold(self) -> Iterator[None]:
        with ExitStack() as stack:
            try:
                stack.enter_context(protected_store(self.root))
                protected, _, markers, checkpoint = _load_locked(self.root, persist_recovery=False)
                self._key = _open_key(protected)
                self._generation = checkpoint.generation.hex()
                self._checkpoint = checkpoint
                self._events = frozenset(marker.event_mac for marker in markers)
                self._sources = frozenset(marker.source_mac for marker in markers)
            except Exception:  # noqa: BLE001 - fail closed without storage or identity details
                self.latch.pause()
                raise RuntimeError("Deletion journal unavailable") from None
            try:
                yield
            finally:
                self._key = None
                self._generation = None
                self._checkpoint = None
                self._events = self._sources = frozenset()

    def require_binding(self, connection: sqlite3.Connection) -> None:
        try:
            row = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
        except sqlite3.Error:
            self.latch.pause()
            raise
        if (not connection.in_transaction or self._generation is None or row is None or not isinstance(row[0], str)
                or _GENERATION.fullmatch(row[0]) is None
                or not hmac.compare_digest(self._generation, row[0])):
            self.latch.pause()
            raise RuntimeError("Deletion journal unavailable")

    def blocks(self, event: Event) -> bool:
        return self.blocks_identity(event.event_id, event.source_id, event.source_event_key)

    def snapshot(self) -> DeletionView:
        if self._key is None or self._checkpoint is None:
            self.latch.pause()
            raise RuntimeError("Deletion journal unavailable")
        return DeletionView(self._checkpoint, self._key, self._events, self._sources)

    def has_markers(self) -> bool:
        if self._key is None:
            self.latch.pause()
            raise RuntimeError("Deletion journal unavailable")
        return bool(self._events or self._sources)

    def available_slots(self, connection: sqlite3.Connection, *, required: int = 0) -> int:
        self.require_binding(connection)
        if self._checkpoint is None:
            self.latch.pause()
            raise RuntimeError("Deletion journal unavailable")
        try:
            return available_slots(connection, self._checkpoint, required=required)
        except (sqlite3.Error, ValueError):
            self.latch.pause()
            raise RuntimeError("Deletion capacity unavailable") from None

    def blocks_identity(self, event_id: object, source_id: object, source_key: object) -> bool:
        if self._key is None:
            self.latch.pause()
            raise RuntimeError("Deletion journal unavailable")
        if (not self._events and not self._sources and type(event_id) is str
                and type(source_id) is str and type(source_key) is str):
            _validate_identity(self._key, event_id, source_id, source_key)
            return False
        event_mac, source_mac = _identity_macs(self._key, event_id, source_id, source_key)
        return event_mac in self._events or source_mac in self._sources
