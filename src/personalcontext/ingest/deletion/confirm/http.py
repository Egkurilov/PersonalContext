"""Single-flight confirmed deletion; a disconnected client has unknown outcome."""

import asyncio
import sqlite3
from functools import partial
from typing import cast
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import Response

from personalcontext.auth.http_input import read_json
from personalcontext.auth.http_routes import check_origin, error
from personalcontext.ingest.deletion.content_quiesced import delete_content_quiesced
from personalcontext.ingest.deletion.preview.snapshot import Scope, snapshot
from personalcontext.ingest.deletion.quiesced import delete_quiesced
from personalcontext.privacy.runtime.read_guard import read_epoch

router = APIRouter(prefix="/api/v1/privacy")


def _input(value: object) -> tuple[str, Scope, dict[str, int]] | None:
    if not isinstance(value, dict) or value.keys() != {"event_id", "scope", "counts", "confirm"} or value["confirm"] is not True:
        return None
    event_id, scope, counts = value["event_id"], value["scope"], value["counts"]
    if not isinstance(event_id, str) or scope not in ("event", "content") or not isinstance(counts, dict):
        return None
    try:
        if str(UUID(event_id)) != event_id:
            return None
    except ValueError:
        return None
    if counts.keys() != {"events", "contents", "jobs"} or any(type(v) is not int or v not in (0, 1) for v in counts.values()):
        return None
    return event_id, cast(Scope, scope), counts


async def _execute(request: Request, event_id: str, scope: Scope, counts: dict[str, int], token: object, csrf: object) -> int:
    app, scheduler = request.app, request.app.state.scheduler
    try:
        latch = app.state.capture_latch
        epoch = read_epoch(latch)
        if epoch is None:
            return 503
        current = await scheduler.writer.submit_rejectable(partial(snapshot, token=token, csrf=csrf, event_id=event_id,
                                                                   scope=scope, latch=latch, epoch=epoch))
        if current is None:
            return 403
        if not current.current(latch):
            return 503
        if current.value != {"scope": scope, **counts} or (scope == "event" and (counts["events"], counts["jobs"]) != (1, 1)) \
                or (scope == "content" and counts != {"events": 0, "contents": 1, "jobs": 0}):
            return 409
        args = {"root": app.state.deletion_root, "token": token, "csrf": csrf, "event_id": event_id}
        if scope == "event":
            deleted = await delete_quiesced(scheduler, app.state.capture_latch, **args, expected_content=counts["contents"])
        else:
            deleted = await delete_content_quiesced(scheduler, app.state.capture_latch, **args)
        return 204 if deleted else 503
    except (sqlite3.Error, RuntimeError, ValueError, OSError, OverflowError):
        return 503


@router.post("/delete-event", response_model=None)
async def delete(request: Request) -> Response:
    if not check_origin(request):
        return error(403, "forbidden")
    if request.query_params:
        return error(400, "invalid_request")
    try:
        value = _input(await read_json(request))
    except OverflowError:
        return error(413, "request_too_large")
    if value is None:
        return error(400, "invalid_request")
    state = request.app.state
    running = getattr(state, "deletion_flight", None)
    if running is not None and not running.done():
        return error(409, "deletion_pending")
    task = asyncio.create_task(_execute(request, *value, request.cookies.get("pc_session"), request.headers.get("x-csrf-token")))
    state.deletion_flight = task
    task.add_done_callback(lambda completed: None if completed.cancelled() else completed.exception())
    status = await asyncio.shield(task)
    return Response(status_code=204, headers={"Cache-Control": "no-store"}) if status == 204 else error(status, {
        403: "forbidden", 409: "preview_changed", 503: "unconfirmed"}[status])
