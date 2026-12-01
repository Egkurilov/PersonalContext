"""Owner-only snapshot of whether automatic retention can be scheduled."""

import sqlite3
import time
from functools import partial
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from personalcontext.auth.http_routes import error
from personalcontext.auth.owner_sessions import session_active
from personalcontext.ingest.deletion.binding import _BINDING, _GENERATION

router = APIRouter(prefix="/api/v1/privacy/retention")
State = Literal["unconfigured", "deferred", "scheduled"]


def _now() -> int:
    return int(time.time())


def retention_snapshot(connection: sqlite3.Connection, *, token: object) -> State | None:
    """The writer authorizer permits session updates but forbids ledger changes."""
    connection.execute("BEGIN IMMEDIATE")
    if not session_active(connection, token, _now()):
        return None
    binding = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
    if binding is None:
        return "unconfigured"
    if not isinstance(binding[0], str) or _GENERATION.fullmatch(binding[0]) is None:
        raise ValueError("Retention status unavailable")
    if connection.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone():
        return "deferred"
    return "scheduled"


@router.get("/status", response_model=None)
async def status(request: Request) -> Response:
    if request.query_params:
        return error(400, "invalid_request")
    scheduler = request.app.state.scheduler
    try:
        state = await scheduler.writer.submit_rejectable(partial(retention_snapshot, token=request.cookies.get("pc_session")))
    except (sqlite3.Error, RuntimeError, ValueError):
        return error(503, "unavailable")
    if state is None:
        return error(401, "unauthorized")
    if (scheduler.task is None or scheduler.task.done() or scheduler.stopping.is_set()
            or scheduler.maintenance is None):
        return error(503, "unavailable")
    return JSONResponse({"state": state}, headers={"Cache-Control": "no-store"})
