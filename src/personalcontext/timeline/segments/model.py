"""Validated interval evidence and derived provenance slices."""

from dataclasses import dataclass
from typing import Literal
from uuid import RFC_4122, UUID

from personalcontext.timeline.intervals.model import Kind, validate_bounds
from personalcontext.timeline.intervals.time import Time

Quality = Literal["measured", "imported", "estimated", "unknown"]
AggregateQuality = Quality | Literal["mixed"]


@dataclass(frozen=True, repr=False)
class EvidenceInterval:
    event_id: str
    device: str
    kind: Kind
    start_ms: Time
    end_ms: Time
    duration_ms: int
    quality: Quality
    policy_version: int

    def __post_init__(self) -> None:
        try:
            if type(self.event_id) is not str or len(self.event_id) != 36:
                raise ValueError
            parsed = UUID(self.event_id)
            if str(parsed) != self.event_id or parsed.variant != RFC_4122 or parsed.version not in (4, 7):
                raise ValueError
            validate_bounds(self.device, self.kind, self.start_ms, self.end_ms)
            if (type(self.duration_ms) is not int or self.duration_ms != self.end_ms - self.start_ms
                    or type(self.quality) is not str or self.quality not in ("measured", "imported", "estimated", "unknown")
                    or (self.kind == "media_play" and self.quality != "measured")
                    or type(self.policy_version) is not int or not 1 <= self.policy_version <= 2**53 - 1):
                raise ValueError
        except (ValueError, TypeError, AttributeError):
            raise ValueError("Invalid interval evidence") from None


@dataclass(frozen=True, repr=False)
class EvidenceRef:
    event_id: str
    kind: Kind
    quality: Quality
    policy_version: int


@dataclass(frozen=True, repr=False)
class Slice:
    device: str
    start_ms: Time
    end_ms: Time
    activity_kind: Literal["app_active", "web_active"] | None
    activity_quality: AggregateQuality | None
    attribution_quality: AggregateQuality | None
    activity_evidence: tuple[EvidenceRef, ...]
    blocker_evidence: tuple[EvidenceRef, ...]
    media_evidence: tuple[EvidenceRef, ...]
