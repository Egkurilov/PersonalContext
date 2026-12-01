"""Build bounded provenance slices from already authorized interval evidence."""

from collections.abc import Iterable

from personalcontext.timeline.segments.model import EvidenceInterval, Slice
from personalcontext.timeline.segments.sweep import sweep

_MAX_INPUT = 100_000
_MAX_OPEN = 256
_MAX_SLICES = 200_000
_MAX_REFERENCES = 1_000_000


def build_slices(values: Iterable[EvidenceInterval]) -> tuple[Slice, ...]:
    seen: dict[str, EvidenceInterval] = {}
    groups: dict[str, list[EvidenceInterval]] = {}
    for count, value in enumerate(values, 1):
        if count > _MAX_INPUT:
            raise ValueError("Interval partition limit exceeded")
        if not isinstance(value, EvidenceInterval):
            raise TypeError("Invalid interval evidence")
        previous = seen.get(value.event_id)
        if previous is not None:
            if previous != value:
                raise ValueError("Conflicting interval identity")
            continue
        seen[value.event_id] = value
        groups.setdefault(value.device, []).append(value)
    result: list[Slice] = []
    references = 0
    for device in sorted(groups):
        for current in sweep(device, groups[device], _MAX_OPEN):
            references += len(current.activity_evidence) + len(current.blocker_evidence) + len(current.media_evidence)
            if len(result) >= _MAX_SLICES or references > _MAX_REFERENCES:
                raise ValueError("Interval partition limit exceeded")
            result.append(current)
    return tuple(result)
