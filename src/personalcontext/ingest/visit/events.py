"""Parse bounded event candidates while retaining per-item failures."""

from pydantic import ValidationError

from personalcontext.ingest.active.model import WebActive
from personalcontext.ingest.ledger.record import Event
from personalcontext.ingest.media.model import MediaPlay
from personalcontext.ingest.visit.model import WebVisit
from personalcontext.ingest.windows.model import AppActive
from personalcontext.ingest.windows.state import WindowsState


def parse_events(values: list[object], device_id: object) -> list[Event | None]:
    events: list[Event | None] = []
    for value in values:
        event: Event | None
        try:
            if type(value) is not dict:
                event = None
            elif value.get("kind") == "media_play":
                event = MediaPlay.model_validate(value)
            elif value.get("kind") == "web_active":
                event = WebActive.model_validate(value)
            elif value.get("kind") == "app_active":
                event = AppActive.model_validate(value)
            elif value.get("kind") in ("idle", "lock"):
                event = WindowsState.model_validate(value)
            else:
                event = WebVisit.model_validate(value)
        except (ValidationError, ValueError, TypeError):
            event = None
        events.append(event if event is not None and event.device_id == device_id else None)
    return events
