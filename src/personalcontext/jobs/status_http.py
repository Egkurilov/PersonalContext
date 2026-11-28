"""Owner-only aggregate queue status without job identities or content."""

import sqlite3
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from personalcontext.auth.http_routes import error
from personalcontext.auth.owner_sessions import session_active

router = APIRouter(prefix="/api/v1/jobs")
_STATES = ("pending", "running", "done", "failed")


@router.get("/status", response_model=None)
async def status(request: Request) -> Response:
    if request.query_params:
        return error(400, "invalid_request")
    token = request.cookies.get("pc_session")

    def read(connection: sqlite3.Connection) -> dict[str, int] | None:
        now = int(time.time())
        if not session_active(connection, token, now):
            return None
        return {state: connection.execute("SELECT count(*) FROM jobs j JOIN events e ON e.job_key=j.idempotency_key "
                                          "WHERE j.status=? AND j.kind='event.normalize.v1' AND e.expires_at>?",
                                          (state, now)).fetchone()[0]
                for state in _STATES}

    try:
        counts = await request.app.state.scheduler.writer.submit(read)
    except (sqlite3.Error, RuntimeError):
        return error(503, "unavailable")
    if counts is None:
        return error(401, "unauthorized")
    return JSONResponse({"scope": "unexpired_event_normalization", **counts}, headers={"Cache-Control": "no-store"})
