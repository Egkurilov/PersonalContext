"""Shared validated metadata envelope for internal capture events."""

from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ConfigDict, Field, StringConstraints, field_validator

from personalcontext.contracts.event_common import EventId, EventQuality
from personalcontext.contracts.event_temporal import EventTemporal
from personalcontext.privacy.sanitizer.text import sanitize_text


class EventEnvelope(EventTemporal):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1]
    event_id: EventId
    device_id: EventId
    source_id: EventId
    source_event_key: Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")] = Field(repr=False)
    quality: EventQuality
    timezone: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=128)]
    policy_version: Annotated[int, Field(strict=True, ge=1, le=2**53 - 1)]
    consent_scope: Literal["metadata"]

    @field_validator("schema_version", mode="before")
    @classmethod
    def version_is_integer(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("Invalid schema version")
        return value

    @field_validator("event_id", "device_id", "source_id")
    @classmethod
    def canonical_uuid(cls, value: str) -> str:
        return str(UUID(value))

    @field_validator("source_event_key")
    @classmethod
    def safe_key(cls, value: str) -> str:
        if sanitize_text(value, 64, allow_multiline=False) != value:
            raise ValueError("Invalid source key")
        return value

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            raise ValueError("Unknown timezone") from None
        return value
