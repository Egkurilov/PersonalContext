"""Do not distinguish absent, denied, expired or conflicting items."""

from fastapi.responses import JSONResponse

from personalcontext.contracts.ingest_confirmation import IngestConfirmation


def confirmation_response(confirmed: list[bool]) -> JSONResponse:
    return JSONResponse(IngestConfirmation(confirmed=confirmed).model_dump(), headers={"Cache-Control": "no-store"})
