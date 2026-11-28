"""Shared structural envelope for internal browser events."""

from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from personalcontext.ingest.envelope import EventEnvelope
from personalcontext.privacy.url_normalize import normalize_url


class WebPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    domain: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=253)]
    url: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=8192)] = Field(repr=False)
    title: Annotated[str, StringConstraints(strict=True, max_length=512)] | None = Field(default=None, repr=False)

    @field_validator("domain")
    @classmethod
    def canonical_domain(cls, value: str) -> str:
        if any(char in "/\\?#@:%" for char in value):
            raise ValueError("Invalid domain")
        try:
            host = urlsplit(normalize_url("https://" + value + "/")).hostname
        except ValueError:
            raise ValueError("Invalid domain") from None
        if host is None:
            raise ValueError("Invalid domain")
        return host


class BrowserProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    collector: Literal["browser"]
    collector_version: Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$", max_length=32)]
    import_id: None


class BrowserEnvelope(EventEnvelope):
    provenance: BrowserProvenance
