"""Measured foreground playback metadata, without media collection."""

from fractions import Fraction
from typing import Annotated, Literal, Self

from pydantic import (
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)

from personalcontext.contracts.event_temporal import UtcTimestamp, _instant
from personalcontext.ingest.active.model import ActivePayload
from personalcontext.ingest.browser.model import BrowserEnvelope
from personalcontext.privacy.sanitizer.text import sanitize_text


class MediaPayload(ActivePayload):
    media_id: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=128,
                                               pattern=r"^[A-Za-z0-9_-]+$")] | None
    author: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=512)] | None

    @field_validator("media_id", "author")
    @classmethod
    def safe_metadata(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None:
            return None
        maximum = 128 if info.field_name == "media_id" else 512
        sanitized = sanitize_text(value, maximum, allow_multiline=False)
        if sanitized is None or not sanitized.strip():
            raise ValueError("Invalid media metadata")
        return sanitized


class MediaPlay(BrowserEnvelope):
    kind: Literal["media_play"]
    quality: Literal["measured"]
    granularity: Literal["interval"]
    ended_at: UtcTimestamp
    duration_ms: Annotated[int, Field(ge=1, le=900000)]
    payload: MediaPayload = Field(repr=False)

    @model_validator(mode="after")
    def duration_matches_interval(self) -> Self:
        if (_instant(self.ended_at) - _instant(self.started_at) != Fraction(self.duration_ms, 1000)
                or _instant(self.observed_at) < _instant(self.ended_at)):
            raise ValueError("Duration does not match interval")
        return self
