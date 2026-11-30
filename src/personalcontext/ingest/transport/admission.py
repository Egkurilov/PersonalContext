"""Bound the number of active ingest requests per application."""

from collections.abc import Awaitable, Callable

from fastapi import Request
from fastapi.responses import Response

from personalcontext.auth.http_routes import error


async def admit(request: Request, process: Callable[[Request], Awaitable[Response]]) -> Response:
    admission = request.app.state.ingest_admission
    if not admission.acquire(blocking=False):
        return error(503, "ingest_overloaded", retry=1)
    try:
        return await process(request)
    finally:
        admission.release()
