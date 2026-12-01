"""Owner-only preview; no event identifiers or content in the response."""

import sqlite3
from functools import partial
from typing import cast
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from personalcontext.auth.http_routes import body_or_error, error
from personalcontext.ingest.deletion.preview.snapshot import Scope, snapshot
from personalcontext.privacy.runtime.read_guard import read_epoch

router = APIRouter(prefix="/api/v1/privacy")


@router.post("/deletion-preview", response_model=None)
async def preview(request: Request) -> Response:
    if request.query_params:
        return error(400, "invalid_request")
    body = await body_or_error(request, {"event_id", "scope"})
    if isinstance(body, Response):
        return body
    event_id, scope = body["event_id"], body["scope"]
    try:
        if str(UUID(event_id)) != event_id or scope not in ("event", "content"):
            return error(400, "invalid_request")
    except ValueError:
        return error(400, "invalid_request")
    latch = request.app.state.capture_latch
    epoch = read_epoch(latch)
    if epoch is None:
        return error(503, "unavailable")
    try:
        result = await request.app.state.scheduler.writer.submit_rejectable(partial(
            snapshot, token=request.cookies.get("pc_session"), csrf=request.headers.get("x-csrf-token"),
            event_id=event_id, scope=cast(Scope, scope), latch=latch, epoch=epoch))
        if result is not None and not result.current(latch):
            return error(503, "unavailable")
    except (sqlite3.Error, RuntimeError, ValueError, OverflowError):
        return error(503, "unavailable")
    if result is None:
        return error(403, "forbidden")
    return JSONResponse(result.value, headers={"Cache-Control": "no-store"})
