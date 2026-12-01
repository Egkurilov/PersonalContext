"""Bounded device ingest; a trusted in-process classifier is required.

The classifier must independently attest every event in the batch, must not
trust payload claims, perform I/O, log or retain input, or return a mixed batch
as ordinary. No production classifier is registered.
"""

import asyncio
import sqlite3
from datetime import UTC, datetime

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.requests import ClientDisconnect

from personalcontext.auth.http_routes import error
from personalcontext.contracts.ingest_result import IngestBatchResult, VisitResult
from personalcontext.devices.scopes import INGEST, authorize_device
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch
from personalcontext.ingest.transport.admission import admit
from personalcontext.ingest.transport.body import BodyLimitExceeded
from personalcontext.ingest.transport.confirm_response import confirmation_response
from personalcontext.ingest.transport.prefilter import prepare_authorized
from personalcontext.ingest.transport.stream import (
    BodyReadTimeout,
    CapturePaused,
    read_active_body,
)
from personalcontext.ingest.visit.parse import InvalidBatch, parse
from personalcontext.jobs.queue_admission import WriterOverloaded
from personalcontext.privacy.policy_store import load_policy
from personalcontext.privacy.runtime.clock import policy_time_valid

router = APIRouter(prefix="/api/v1/ingest")


@router.post("/batch", response_model=None)
async def ingest_batch(request: Request) -> Response:
    return await admit(request, _ingest_batch)


async def _ingest_batch(request: Request, *, confirm: bool = False) -> Response:
    authorization = request.headers.getlist("authorization")
    device_ids = request.headers.getlist("x-device-id")
    if len(authorization) != 1 or not authorization[0].startswith("Bearer ") or len(device_ids) != 1:
        return error(401, "unauthorized")
    classifier = getattr(request.app.state, "ingest_classifier", None)
    if not callable(classifier):
        return error(503, "ingest_unavailable")
    token, device_id = authorization[0][7:], device_ids[0]
    origin = request.scope.get("personalcontext.extension_origin")
    writer, latch = request.app.state.scheduler.writer, request.app.state.capture_latch
    try:
        authorized = await writer.submit_rejectable(lambda c: authorize_device(c, token, device_id, INGEST, origin))
        if not authorized:
            return error(401, "unauthorized")

        def policy_ready(connection: sqlite3.Connection) -> str:
            policy = load_policy(connection)
            if policy is None:
                return "unavailable"
            if policy.paused or not policy_time_valid(latch, policy, datetime.now(UTC)):
                return "paused"
            return "ok"
        state = await writer.submit_rejectable(policy_ready)
        if state != "ok":
            latch.pause()
            await asyncio.to_thread(latch.drain, 10)
            return error(403 if state == "paused" else 503, "capture_paused" if state == "paused" else "ingest_unavailable")
        ticket = latch.ticket()
        if ticket is None:
            return error(403, "capture_paused")
        gate = DeletionGate(request.app.state.deletion_root, latch)
        def require_journal(connection: sqlite3.Connection) -> None:
            with gate.hold():
                connection.execute("BEGIN IMMEDIATE")
                try:
                    gate.require_binding(connection)
                finally:
                    connection.rollback()

        await writer.submit_rejectable(require_journal)
        content_types = request.headers.getlist("content-type")
        if len(content_types) != 1 or content_types[0].split(";", 1)[0].strip().lower() != "application/json":
            return error(400, "invalid_request")
        raw = await read_active_body(request.stream(), latch, ticket,
                                     on_detached=request.scope["personalcontext.ingest_detach"])
        values = parse(raw)
        indices, filtered, context, codes = await writer.submit_rejectable(lambda c: prepare_authorized(c, values, token=token,
            device_id=device_id, origin=origin, latch=latch, ticket=ticket, gate=gate, classifier=classifier))
        if not indices:
            if confirm:
                return confirmation_response([False] * len(values))
            response = IngestBatchResult(results=["rejected"] * len(values), codes=codes)
            return JSONResponse(response.model_dump(), headers={"Cache-Control": "no-store"})
        if context is None:
            return error(403, "classification_denied")
        selected = await submit_journal_guarded_batch(writer, latch, token, device_id, filtered, context,
            root=request.app.state.deletion_root, origin=origin, _capture_ticket=ticket, _reject_overload=True, _confirm_only=confirm)
        results: list[VisitResult] = ["rejected"] * len(values)
        for index, result in zip(indices, selected, strict=True):
            results[index] = result
            codes[index] = "identity_conflict" if result == "conflict" else "not_committed" if result == "rejected" else None
        return (confirmation_response([result == "duplicate" for result in results]) if confirm else
                JSONResponse(IngestBatchResult(results=results, codes=codes).model_dump(), headers={"Cache-Control": "no-store"}))
    except BodyLimitExceeded:
        return error(413, "request_too_large")
    except BodyReadTimeout:
        return error(408, "request_timeout")
    except CapturePaused:
        return error(403, "capture_paused")
    except (InvalidBatch, ClientDisconnect):
        return error(400, "invalid_request")
    except WriterOverloaded:
        return error(503, "ingest_overloaded", retry=1)
    except Exception:  # noqa: BLE001 - fail closed without exposing input or classifier errors
        latch.pause()
        await asyncio.to_thread(latch.drain, 10)
        return error(503, "ingest_unavailable")
