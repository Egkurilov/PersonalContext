"""Owner-only capacity status; no identities or journal contents leave the host."""

import asyncio
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from personalcontext.auth.http_routes import error
from personalcontext.ingest.deletion.capacity_status.authorize import authorize_capacity
from personalcontext.ingest.deletion.capacity_status.snapshot import (
    CapacitySnapshot,
    scan,
)
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.jobs.status_flight import StatusFlight
from personalcontext.jobs.writer import Writer

router = APIRouter(prefix="/api/v1/privacy/deletion-journal")
_SLOT = threading.BoundedSemaphore(1)
_READER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="capacity-reader")
_TASKS: set[asyncio.Task[CapacitySnapshot | None]] = set()


async def _read(writer: Writer, token: object, gate: DeletionGate) -> CapacitySnapshot | None:
    if not _SLOT.acquire(blocking=False):
        raise RuntimeError("Capacity reader busy")
    flight = StatusFlight(_SLOT)
    async def work() -> CapacitySnapshot | None:
        reader = _READER.submit(scan, writer.path, token, gate)
        flight.track(reader)
        snapshot = await asyncio.wrap_future(reader)
        if snapshot is None:
            return None
        final = writer.submit_future_rejectable(partial(authorize_capacity, token=token, minimum=snapshot["observed_at"]))
        flight.track(final)
        return snapshot if await asyncio.wrap_future(final) else None
    try:
        task = asyncio.create_task(work())
    except BaseException:
        flight.finish()
        raise
    _TASKS.add(task)
    def done(completed: asyncio.Task[CapacitySnapshot | None]) -> None:
        _TASKS.discard(completed)
        flight.finish()
        if not completed.cancelled():
            completed.exception()
    task.add_done_callback(done)
    return await asyncio.shield(task)


@router.get("/capacity", response_model=None)
async def capacity(request: Request) -> Response:
    if request.query_params:
        return error(400, "invalid_request")
    token = request.cookies.get("pc_session")
    try:
        writer = request.app.state.scheduler.writer
        if not await writer.submit_rejectable(partial(authorize_capacity, token=token)):
            return error(401, "unauthorized")
        gate = DeletionGate(request.app.state.deletion_root, request.app.state.capture_latch)
        snapshot = await _read(writer, token, gate)
    except (sqlite3.Error, RuntimeError, ValueError, OSError):
        return error(503, "unavailable")
    if snapshot is None:
        return error(401, "unauthorized")
    return JSONResponse({"state": snapshot["state"], "remaining": snapshot["remaining"]}, headers={"Cache-Control": "no-store"})
