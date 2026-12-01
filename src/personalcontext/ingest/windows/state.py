"""Minimal Windows idle/lock metadata; no foreground data or collector."""

from fractions import Fraction
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from personalcontext.contracts.event_temporal import _instant
from personalcontext.ingest.envelope import EventEnvelope
from personalcontext.ingest.windows.model import WindowsProvenance


class EmptyStatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class WindowsState(EventEnvelope):
    model_config = ConfigDict(json_schema_extra={"allOf": [{
        "if": {"properties": {"granularity": {"const": "point"}}, "required": ["granularity"]},
        "then": {"properties": {"kind": {"const": "lock"}, "duration_ms": {"type": "null"},
                                "ended_at": {"type": "null"}}},
    }]})
    kind: Literal["idle", "lock"]
    granularity: Literal["point", "interval"]
    provenance: WindowsProvenance
    payload: EmptyStatePayload = Field(repr=False)

    @model_validator(mode="after")
    def duration_matches_interval(self) -> Self:
        if self.granularity == "point" and (self.kind != "lock" or self.ended_at is not None):
            raise ValueError("Point state must be a lock without an end")
        if (self.duration_ms is not None and
                (self.ended_at is None or _instant(self.ended_at) - _instant(self.started_at) != Fraction(self.duration_ms, 1000))):
            raise ValueError("Duration does not match interval")
        return self
