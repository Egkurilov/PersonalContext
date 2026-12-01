"""Validated measured spans for the interval-union stage only."""

from dataclasses import dataclass
from typing import Literal

from personalcontext.timeline.intervals.time import Time, valid_time

Kind = Literal["app_active", "web_active", "media_play", "idle", "lock"]
_KINDS = frozenset({"app_active", "web_active", "media_play", "idle", "lock"})
_MIN_DATE_MS = -62_135_596_800_000
_MAX_DATE_EXCLUSIVE_MS = 253_402_300_800_000


def validate_bounds(device: str, kind: Kind, start_ms: Time, end_ms: Time) -> None:
    if (type(device) is not str or not 1 <= len(device) <= 128
            or type(kind) is not str or kind not in _KINDS
            or not valid_time(start_ms) or not valid_time(end_ms)
            or not _MIN_DATE_MS <= start_ms < end_ms < _MAX_DATE_EXCLUSIVE_MS
            or end_ms - start_ms > 900_000):
        raise ValueError("Invalid interval bounds")


@dataclass(frozen=True, repr=False)
class Interval:
    device: str
    kind: Kind
    start_ms: Time
    end_ms: Time
    quality: Literal["measured"]

    def __post_init__(self) -> None:
        validate_bounds(self.device, self.kind, self.start_ms, self.end_ms)
        if type(self.quality) is not str or self.quality != "measured":
            raise ValueError("Invalid measured interval")


@dataclass(frozen=True, repr=False)
class DeviceSummary:
    device: str
    browser_ms: Time
    app_ms: Time
    active_ms: Time
    media_ms: Time


@dataclass(frozen=True, repr=False)
class Summary:
    devices: tuple[DeviceSummary, ...]
    wall_ms: Time
    concurrent: bool
