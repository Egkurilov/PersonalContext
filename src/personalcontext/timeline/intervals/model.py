"""Validated measured spans for the interval-union stage only."""

from dataclasses import dataclass
from typing import Literal

Kind = Literal["app_active", "web_active", "media_play", "idle", "lock"]
_KINDS = frozenset({"app_active", "web_active", "media_play", "idle", "lock"})
_MAX_DATE_MS = 253_402_300_799_999


@dataclass(frozen=True, repr=False)
class Interval:
    device: str
    kind: Kind
    start_ms: int
    end_ms: int
    quality: Literal["measured"] = "measured"

    def __post_init__(self) -> None:
        if (type(self.device) is not str or not 1 <= len(self.device) <= 128
                or type(self.kind) is not str or self.kind not in _KINDS
                or type(self.quality) is not str or self.quality != "measured"
                or type(self.start_ms) is not int or type(self.end_ms) is not int
                or not 0 <= self.start_ms < self.end_ms <= _MAX_DATE_MS
                or self.end_ms - self.start_ms > 900_000):
            raise ValueError("Invalid measured interval")


@dataclass(frozen=True, repr=False)
class DeviceSummary:
    device: str
    browser_ms: int
    app_ms: int
    active_ms: int
    media_ms: int


@dataclass(frozen=True, repr=False)
class Summary:
    devices: tuple[DeviceSummary, ...]
    wall_ms: int
    concurrent: bool
