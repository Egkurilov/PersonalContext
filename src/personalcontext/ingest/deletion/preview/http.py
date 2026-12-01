"""Owner-only preview; no event identifiers or content in the response."""

import sqlite3
from typing import cast
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from personalcontext.auth.http_routes import body_or_error, error
from personalcontext.ingest.deletion.preview.guarded import guarded_snapshot
from personalcontext.ingest.deletion.preview.snapshot import Scope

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
    try:
        app = request.app
        result = await guarded_snapshot(app.state.scheduler.writer, app.state.capture_latch, app.state.deletion_root,
            token=request.cookies.get("pc_session"), csrf=request.headers.get("x-csrf-token"), event_id=event_id, scope=cast(Scope, scope))
        if result is not None and not result.current(app.state.capture_latch):
            return error(503, "unavailable")
    except (sqlite3.Error, RuntimeError, ValueError, OverflowError, OSError):
        return error(503, "unavailable")
    if result is None:
        return error(403, "forbidden")
    deletable = (scope == "event" and (result.value["events"], result.value["jobs"]) == (1, 1)
                 or scope == "content" and result.value["contents"] == 1)
    try:
        confirmation = app.state.deletion_confirmations.issue(request.cookies.get("pc_session"), event_id, result) if deletable else None
    except (RuntimeError, ValueError):
        return error(503, "unavailable")
    return JSONResponse({**result.value, "confirmation_token": confirmation}, headers={"Cache-Control": "no-store"})
