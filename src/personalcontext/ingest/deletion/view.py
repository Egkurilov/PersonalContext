"""Immutable verified journal view for a short-lived read snapshot."""

from dataclasses import dataclass, field

from personalcontext.ingest.deletion.checkpoint import Checkpoint
from personalcontext.ingest.deletion.marker import deletion_marker


@dataclass(frozen=True, repr=False)
class DeletionView:
    checkpoint: Checkpoint = field(repr=False)
    key: bytes = field(repr=False)
    events: frozenset[bytes] = field(repr=False)
    sources: frozenset[bytes] = field(repr=False)

    def blocks(self, event: object, source: object, source_key: object) -> bool:
        if not self.events and not self.sources:
            return False
        marker = deletion_marker(self.key, event, source, source_key)
        return marker.event_mac in self.events or marker.source_mac in self.sources
