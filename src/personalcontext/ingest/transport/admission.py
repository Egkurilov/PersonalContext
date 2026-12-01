"""Bound the number of active ingest requests per application."""

import asyncio
from collections.abc import Awaitable, Callable

from fastapi import Request
from fastapi.responses import Response

from personalcontext.auth.http_routes import error


async def admit(request: Request, process: Callable[[Request], Awaitable[Response]]) -> Response:
    admission = request.app.state.ingest_admission
    if not admission.acquire(blocking=False):
        return error(503, "ingest_overloaded", retry=1)
    detached = False

    def retain_until_done(task: asyncio.Task[bytes]) -> None:
        nonlocal detached
        if detached:
            raise RuntimeError("Ingest slot already retained")
        detached = True

        def finish(completed: asyncio.Task[bytes]) -> None:
            if not completed.cancelled():
                completed.exception()  # Consume failures without logging request content.
            admission.release()

        task.add_done_callback(finish)

    try:
        request.scope["personalcontext.ingest_detach"] = retain_until_done
        try:
            return await process(request)
        finally:
            request.scope.pop("personalcontext.ingest_detach", None)
    finally:
        if not detached:
            admission.release()
