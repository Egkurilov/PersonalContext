"""Current per-item response contract for bounded ingest batches."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from personalcontext.contracts.ingest_batch import MAX_BATCH_ITEMS

VisitResult = Literal["accepted", "duplicate", "conflict", "rejected"]


class IngestBatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: Annotated[list[VisitResult], Field(max_length=MAX_BATCH_ITEMS)]
