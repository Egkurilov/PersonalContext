"""Convert validated event models without inferring unobserved duration."""

from dataclasses import dataclass
from typing import Literal

from pydantic import ValidationError

from personalcontext.contracts.event_temporal import _instant
from personalcontext.ingest.active.model import WebActive
from personalcontext.ingest.media.model import MediaPlay
from personalcontext.ingest.visit.model import WebVisit
from personalcontext.ingest.windows.model import AppActive
from personalcontext.ingest.windows.state import WindowsState
from personalcontext.timeline.intervals.time import Time
from personalcontext.timeline.segments.model import EvidenceInterval

Event = WebVisit | WebActive | MediaPlay | AppActive | WindowsState
Status = Literal["interval", "point", "missing_duration", "zero_duration", "unproven_end"]
_EPOCH = _instant("1970-01-01T00:00:00Z")


@dataclass(frozen=True, repr=False)
class Conversion:
    event_id: str
    status: Status
    interval: EvidenceInterval | None


def _milliseconds(value: str) -> Time:
    result = (_instant(value) - _EPOCH) * 1000
    return result.numerator if result.denominator == 1 else result


def convert_event(event: Event) -> Conversion:
    """The caller must separately enforce source trust, consent, expiry and deletion."""
    if type(event) not in (WebVisit, WebActive, MediaPlay, AppActive, WindowsState):
        raise TypeError("Invalid timeline event")
    try:
        current = type(event).model_validate(event.model_dump(mode="python", warnings=False), strict=True)
        if isinstance(current, WebVisit) or current.granularity == "point":
            return Conversion(current.event_id, "point", None)
        if current.duration_ms is None or current.ended_at is None:
            return Conversion(current.event_id, "missing_duration", None)
        if current.duration_ms == 0:
            return Conversion(current.event_id, "zero_duration", None)
        if _instant(current.observed_at) < _instant(current.ended_at):
            return Conversion(current.event_id, "unproven_end", None)
        result = EvidenceInterval(current.event_id, current.device_id, current.kind, _milliseconds(current.started_at),
                                  _milliseconds(current.ended_at), current.duration_ms, current.quality, current.policy_version)
        return Conversion(current.event_id, "interval", result)
    except (ValidationError, ValueError, TypeError, AttributeError):
        raise ValueError("Invalid timeline event") from None
