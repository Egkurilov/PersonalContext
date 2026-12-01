"""Positive-only confirmation of an exact already-committed event."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from personalcontext.contracts.ingest_batch import MAX_BATCH_ITEMS


class IngestConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: Annotated[list[StrictBool], Field(max_length=MAX_BATCH_ITEMS)]
