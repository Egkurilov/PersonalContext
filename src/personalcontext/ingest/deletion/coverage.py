"""Index authenticated markers without discarding either deletion identity."""

from collections.abc import Iterable

from personalcontext.ingest.deletion.marker import DeletionMarker


class MarkerCoverage:
    def __init__(self, markers: Iterable[DeletionMarker]) -> None:
        self.events: set[bytes] = set()
        self.sources: set[bytes] = set()
        for marker in markers:
            self.add(marker)

    def add(self, marker: DeletionMarker) -> None:
        self.events.add(marker.event_mac)
        self.sources.add(marker.source_mac)

    def covers(self, marker: DeletionMarker, alternate: DeletionMarker | None = None) -> bool:
        event = marker.event_mac in self.events or (alternate is not None and alternate.event_mac in self.events)
        source = marker.source_mac in self.sources or (alternate is not None and alternate.source_mac in self.sources)
        return event and source
