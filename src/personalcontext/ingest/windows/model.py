"""Structural model for internally classified Windows foreground intervals."""

from fractions import Fraction
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from personalcontext.contracts.event_temporal import _instant
from personalcontext.ingest.envelope import EventEnvelope


class AppPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    app: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=128)] = Field(repr=False)
    title: Annotated[str, StringConstraints(strict=True, max_length=512)] | None = Field(default=None, repr=False)


class WindowsProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    collector: Literal["windows"]
    collector_version: Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$", max_length=32)]
    import_id: None


class AppActive(EventEnvelope):
    kind: Literal["app_active"]
    granularity: Literal["interval"]
    provenance: WindowsProvenance
    payload: AppPayload = Field(repr=False)

    @model_validator(mode="after")
    def duration_matches_interval(self) -> Self:
        if (self.duration_ms is not None and
                (self.ended_at is None or _instant(self.ended_at) - _instant(self.started_at) != Fraction(self.duration_ms, 1000))):
            raise ValueError("Duration does not match interval")
        return self
