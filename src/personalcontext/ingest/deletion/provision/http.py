"""Explicit owner-only creation and binding of an empty deletion journal."""

import asyncio
import sqlite3
import time
from functools import partial

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from personalcontext.auth.http_routes import check_origin, error
from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.provision.directory_async import check_directory
from personalcontext.ingest.deletion.provision.eligibility import eligibility_snapshot
from personalcontext.ingest.deletion.provision.service import preflight, provision
from personalcontext.privacy.owner_http.pause_auth import authorize_pause

router = APIRouter(prefix="/api/v1/privacy/deletion-journal")


@router.get("/eligibility", response_model=None)
async def eligibility(request: Request) -> Response:
    if request.query_params:
        return error(400, "invalid_request")
    writer, token = request.app.state.scheduler.writer, request.cookies.get("pc_session")
    check = partial(eligibility_snapshot, token=token, fresh=request.app.state.deletion_fresh_profile)
    try:
        active, state = await writer.submit_rejectable(check)
        if not active:
            return error(401, "unauthorized")
        if state == "ready":
            directory = await check_directory(request.app.state.deletion_root)
            active, state = await writer.submit_rejectable(check)
            if not active:
                return error(401, "unauthorized")
            if state == "ready":
                state = directory
    except (sqlite3.Error, RuntimeError, ValueError, OSError):
        return error(503, "unavailable")
    return JSONResponse({"state": state}, headers={"Cache-Control": "no-store"})


@router.post("", response_model=None)
async def create_journal(request: Request) -> Response:
    if not check_origin(request):
        return error(403, "forbidden")
    token, csrf = request.cookies.get("pc_session"), request.headers.get("x-csrf-token")
    try:
        if not await authorize_pause(request):
            return error(403, "forbidden")
        if not request.app.state.deletion_fresh_profile:
            return error(409, "conflict")
        latch = request.app.state.capture_latch
        latch.pause()
        if not await asyncio.to_thread(latch.drain, 10):
            return error(503, "pause_pending")
        async with request.app.state.deletion_provision_lock:
            writer, root = request.app.state.scheduler.writer, request.app.state.deletion_root
            status = await writer.submit(lambda connection: preflight(connection, token, csrf, int(time.time())))
            if status != "ok":
                return error(403 if status == "forbidden" else 409, status)
            await asyncio.to_thread(provision, root)
            bound = await writer.submit(lambda connection: bind_journal(connection, root=root, token=token,
                                                                        csrf=csrf, now=int(time.time())))
            if not bound:
                return error(409, "conflict")
    except (sqlite3.Error, RuntimeError, ValueError, OSError):
        return error(503, "unavailable")
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
