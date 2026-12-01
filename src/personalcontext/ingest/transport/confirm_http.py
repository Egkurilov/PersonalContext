"""Positive-only confirmation shares ingest authentication and admission."""

from fastapi import APIRouter, Request
from fastapi.responses import Response

from personalcontext.ingest.transport.admission import admit
from personalcontext.ingest.transport.http import _ingest_batch

router = APIRouter(prefix="/api/v1/ingest")


@router.post("/confirm", response_model=None)
async def confirm(request: Request) -> Response:
    async def process(current: Request) -> Response:
        return await _ingest_batch(current, confirm=True)

    return await admit(request, process)
