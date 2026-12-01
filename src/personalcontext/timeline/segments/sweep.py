"""Deterministic half-open sweep of one device's already validated evidence."""

from collections.abc import Iterator
from typing import Literal

from personalcontext.timeline.intervals.time import Time
from personalcontext.timeline.segments.model import (
    AggregateQuality,
    EvidenceInterval,
    EvidenceRef,
    Quality,
    Slice,
)

_RANK: dict[Quality, int] = {"measured": 0, "imported": 1, "estimated": 2, "unknown": 3}


def _references(values: list[EvidenceInterval]) -> tuple[EvidenceRef, ...]:
    return tuple(EvidenceRef(value.event_id, value.kind, value.quality, value.policy_version)
                 for value in sorted(values, key=lambda value: value.event_id))


def _quality(values: list[EvidenceInterval]) -> AggregateQuality | None:
    qualities = {value.quality for value in values}
    if "imported" in qualities and len(qualities) > 1:
        return "mixed"
    return min((value.quality for value in values), key=_RANK.__getitem__, default=None)


def sweep(device: str, values: list[EvidenceInterval], max_open: int) -> Iterator[Slice]:
    boundaries: dict[Time, tuple[list[EvidenceInterval], list[EvidenceInterval]]] = {}
    for value in values:
        boundaries.setdefault(value.start_ms, ([], []))[0].append(value)
        boundaries.setdefault(value.end_ms, ([], []))[1].append(value)
    times = sorted(boundaries)
    active: dict[str, EvidenceInterval] = {}
    for index, now in enumerate(times[:-1]):
        starts, ends = boundaries[now]
        for value in ends:
            active.pop(value.event_id)
        for value in starts:
            active[value.event_id] = value
        if len(active) > max_open:
            raise ValueError("Interval partition limit exceeded")
        if not active:
            continue
        activity = [value for value in active.values() if value.kind in ("app_active", "web_active")]
        blockers = [value for value in active.values() if value.kind in ("idle", "lock")]
        media = [value for value in active.values() if value.kind == "media_play"]
        browsers = [value for value in activity if value.kind == "web_active"]
        kind: Literal["app_active", "web_active"] | None = None if blockers or not activity else "web_active" if browsers else "app_active"
        primary = browsers if browsers else activity
        yield Slice(device, now, times[index + 1], kind, _quality(activity) if kind else None,
                    _quality(primary) if kind else None, _references(activity), _references(blockers), _references(media))
