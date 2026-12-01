"""Owner-only aggregate queue status without job identities or content."""

import asyncio
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from personalcontext.auth.http_routes import error
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.jobs.status_counts import STATES
from personalcontext.jobs.status_flight import StatusFlight
from personalcontext.jobs.status_snapshot import scan
from personalcontext.jobs.status_writer import status_authorization, status_completion
from personalcontext.jobs.writer import Writer

router = APIRouter(prefix="/api/v1/jobs")
_SLOT = threading.BoundedSemaphore(1)
_READER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="status-reader")
_TASKS: set[asyncio.Task[dict[str, int] | Literal["expired"] | None]] = set()


async def _guarded_count(writer: Writer, token: object, gate: DeletionGate) -> dict[str, int] | Literal["expired"] | None:
    if not _SLOT.acquire(blocking=False):
        raise RuntimeError("Status reader busy")
    flight = StatusFlight(_SLOT)

    async def work() -> dict[str, int] | Literal["expired"] | None:
        reader = _READER.submit(scan, writer.path, token, int(time.time()), gate)
        flight.track(reader)
        snapshot = await asyncio.wrap_future(reader)
        if snapshot is None:
            return None
        written = writer.submit_future_rejectable(partial(status_completion, token=token, gate=gate, snapshot=snapshot))
        flight.track(written)
        return await asyncio.wrap_future(written)

    try:
        task = asyncio.create_task(work())
    except BaseException:
        flight.finish()
        raise
    _TASKS.add(task)

    def done(completed: asyncio.Task[dict[str, int] | Literal["expired"] | None]) -> None:
        _TASKS.discard(completed)
        flight.finish()
        if not completed.cancelled():
            completed.exception()

    task.add_done_callback(done)
    return await asyncio.shield(task)


@router.get("/status", response_model=None)
async def status(request: Request) -> Response:
    if request.query_params:
        return error(400, "invalid_request")
    token = request.cookies.get("pc_session")

    try:
        writer = request.app.state.scheduler.writer
        authorized, empty = await writer.submit_rejectable(partial(status_authorization, token=token))
        if not authorized:
            return error(401, "unauthorized")
        gate = DeletionGate(request.app.state.deletion_root, request.app.state.capture_latch)
        counts: dict[str, int] | Literal["expired"] | None
        if empty:
            counts = dict.fromkeys(STATES, 0)
        else:
            counts = await _guarded_count(writer, token, gate)
    except (sqlite3.Error, RuntimeError, ValueError):
        return error(503, "unavailable")
    if counts is None:
        return error(401, "unauthorized")
    if counts == "expired":
        return error(503, "unavailable")
    scheduler = request.app.state.scheduler
    handler = scheduler.leased_handlers.get("event.normalize.v1") or scheduler.handlers.get("event.normalize.v1")
    return JSONResponse({"scope": "unexpired_event_normalization", **counts, "handler_registered": callable(handler)},
                        headers={"Cache-Control": "no-store"})
