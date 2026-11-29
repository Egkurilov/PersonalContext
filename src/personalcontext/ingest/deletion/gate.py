"""Hold authenticated deletion state across a guarded capture transaction."""

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

from personalcontext.ingest.deletion.key_vault import _open_key
from personalcontext.ingest.deletion.marker import deletion_marker
from personalcontext.ingest.deletion.store import _load_locked
from personalcontext.ingest.deletion.store_guard import protected_store
from personalcontext.ingest.ledger.record import Event
from personalcontext.privacy.runtime.latch import CaptureLatch


class DeletionGate:
    def __init__(self, root: Path, latch: CaptureLatch) -> None:
        self.root, self.latch = root, latch
        self._key: bytes | None = None
        self._events: frozenset[bytes] = frozenset()
        self._sources: frozenset[bytes] = frozenset()

    @contextmanager
    def hold(self) -> Iterator[None]:
        with ExitStack() as stack:
            try:
                stack.enter_context(protected_store(self.root))
                protected, _, markers, _ = _load_locked(self.root)
                self._key = _open_key(protected)
                self._events = frozenset(marker.event_mac for marker in markers)
                self._sources = frozenset(marker.source_mac for marker in markers)
            except Exception:  # noqa: BLE001 - fail closed without storage or identity details
                self.latch.pause()
                raise RuntimeError("Deletion journal unavailable") from None
            try:
                yield
            finally:
                self._key = None
                self._events = self._sources = frozenset()

    def blocks(self, event: Event) -> bool:
        if self._key is None:
            self.latch.pause()
            raise RuntimeError("Deletion journal unavailable")
        marker = deletion_marker(self._key, event.event_id, event.source_id, event.source_event_key)
        return marker.event_mac in self._events or marker.source_mac in self._sources
