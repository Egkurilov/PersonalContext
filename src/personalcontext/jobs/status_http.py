"""Owner-only aggregate queue status without job identities or content."""

import asyncio
import sqlite3
import time
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from personalcontext.auth.http_routes import error
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.jobs.status_counts import (
    STATES,
    authorize_and_empty,
    finish_snapshot,
)
from personalcontext.jobs.status_snapshot import scan

router = APIRouter(prefix="/api/v1/jobs")


@router.get("/status", response_model=None)
async def status(request: Request) -> Response:
    if request.query_params:
        return error(400, "invalid_request")
    token = request.cookies.get("pc_session")

    try:
        writer = request.app.state.scheduler.writer
        authorized, empty = await writer.submit(lambda c: authorize_and_empty(c, token, int(time.time())))
        if not authorized:
            return error(401, "unauthorized")
        gate = DeletionGate(request.app.state.deletion_root, request.app.state.capture_latch)
        counts: dict[str, int] | Literal["expired"] | None
        if empty:
            counts = dict.fromkeys(STATES, 0)
        else:
            snapshot = await asyncio.to_thread(scan, writer.path, token, int(time.time()), gate)
            if snapshot is None:
                return error(401, "unauthorized")
            counts = await writer.submit(lambda c: finish_snapshot(c, token, int(time.time()), gate, snapshot))
    except (sqlite3.Error, RuntimeError, ValueError):
        return error(503, "unavailable")
    if counts is None:
        return error(401, "unauthorized")
    if counts == "expired":
        return error(503, "unavailable")
    return JSONResponse({"scope": "unexpired_event_normalization", **counts}, headers={"Cache-Control": "no-store"})
