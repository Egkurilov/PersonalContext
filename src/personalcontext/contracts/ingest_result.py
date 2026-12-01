"""Current per-item response contract for bounded ingest batches."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from personalcontext.contracts.ingest_batch import MAX_BATCH_ITEMS

VisitResult = Literal["accepted", "duplicate", "conflict", "rejected"]
ItemCode = Literal["invalid_event", "not_permitted", "not_committed", "identity_conflict"]


class IngestBatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: Annotated[list[VisitResult], Field(max_length=MAX_BATCH_ITEMS)]
    codes: Annotated[list[ItemCode | None], Field(max_length=MAX_BATCH_ITEMS)]

    @model_validator(mode="after")
    def matching_codes(self) -> Self:
        if len(self.results) != len(self.codes):
            raise ValueError("Mismatched batch response")
        for result, code in zip(self.results, self.codes, strict=True):
            if ((result in ("accepted", "duplicate") and code is not None)
                    or (result == "conflict" and code != "identity_conflict")
                    or (result == "rejected" and code not in ("invalid_event", "not_permitted", "not_committed"))):
                raise ValueError("Mismatched batch response")
        return self
