"""Local owner controls for a stopped retention clock."""

import asyncio
import sqlite3
import time
from functools import partial

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from personalcontext.auth.http_routes import check_origin, error
from personalcontext.ingest.deletion.clock_recovery.latch import reserve, reserved
from personalcontext.ingest.deletion.clock_recovery.lifecycle import mark_completed
from personalcontext.ingest.deletion.clock_recovery.service import recover_clock
from personalcontext.ingest.deletion.retention_clock import (
    RetentionClockError,
    _monotonic_seconds,
)
from personalcontext.ingest.deletion.retention_status import retention_snapshot
from personalcontext.network.boundary import LocalBoundary
from personalcontext.privacy.owner_http.pause_auth import authorize_pause

router = APIRouter(prefix="/api/v1/privacy/retention/clock")


def _clock_failed(request: Request) -> bool:
    task = request.app.state.scheduler.task
    return bool(task is not None and task.done() and not task.cancelled()
                and isinstance(task.exception(), RetentionClockError))


def _local(request: Request) -> bool:
    return isinstance(request.scope.get("personalcontext.boundary", LocalBoundary()), LocalBoundary)


@router.get("/status", response_model=None)
async def status(request: Request) -> Response:
    if not _local(request) or request.query_params:
        return error(403 if not _local(request) else 400, "forbidden" if not _local(request) else "invalid_request")
    try:
        state = await request.app.state.scheduler.writer.submit_rejectable(
            partial(retention_snapshot, token=request.cookies.get("pc_session")))
    except (sqlite3.Error, RuntimeError, ValueError):
        return error(503, "unavailable")
    if state is None:
        return error(401, "unauthorized")
    attempted = request.app.state.retention_clock_recovery_attempted
    result = "restart_required" if attempted else "clock_error" if _clock_failed(request) else "unavailable"
    return JSONResponse({"state": result}, headers={"Cache-Control": "no-store"})


@router.post("/recover", response_model=None)
async def recover(request: Request) -> Response:
    if (not _local(request) or not check_origin(request)
            or request.headers.getlist("x-pc-confirmation") != ["verified-system-time"]):
        return error(403, "forbidden")
    if request.query_params:
        return error(400, "invalid_request")
    try:
        if not await authorize_pause(request):
            return error(403, "forbidden")
        async with request.app.state.retention_clock_recovery_lock:
            latch, scheduler = request.app.state.capture_latch, request.app.state.scheduler
            if request.app.state.retention_clock_recovery_attempted or not _clock_failed(request) or not latch.is_paused():
                return error(409, "conflict")
            reservation = reserve(latch)
            if reservation is None:
                return error(409, "conflict")
            request.app.state.retention_clock_recovery_attempted = True
            if not await asyncio.to_thread(latch.drain, 10):
                return error(503, "pause_pending")
            if not _clock_failed(request) or not reserved(latch, reservation):
                return error(409, "conflict")
            future = scheduler.writer.submit_future_rejectable(partial(
                recover_clock, root=request.app.state.deletion_root, latch=latch, reservation=reservation,
                token=request.cookies.get("pc_session"), csrf=request.headers.get("x-csrf-token"),
                clock=lambda: int(time.time()), monotonic=_monotonic_seconds))
            future.add_done_callback(partial(mark_completed, request.app))
            result = await asyncio.wrap_future(future)
    except (sqlite3.Error, RuntimeError, ValueError, OSError):
        return error(503, "unavailable")
    if result != "ok":
        return error(403 if result == "forbidden" else 409, result)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
