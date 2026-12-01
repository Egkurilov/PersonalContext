"""Common atomic ledger checks and writes for already sanitized metadata."""

import hashlib
import json
import sqlite3
from collections.abc import Callable
from datetime import datetime
from fractions import Fraction

from personalcontext.contracts.event_temporal import _instant
from personalcontext.contracts.ingest_result import VisitResult as VisitResult  # noqa: PLC0414 - public re-export
from personalcontext.ingest.active.model import WebActive
from personalcontext.ingest.media.model import MediaPlay
from personalcontext.ingest.visit.model import WebVisit
from personalcontext.ingest.windows.model import AppActive
from personalcontext.ingest.windows.state import WindowsState
from personalcontext.privacy.capture_policy import CaptureRequest

Event = WebVisit | WebActive | MediaPlay | AppActive | WindowsState
_RETENTION = 90 * 86400
_EPOCH = _instant("1970-01-01T00:00:00Z")


def preflight(connection: sqlite3.Connection, event: Event, kind: str,
              clock: Callable[[], datetime]) -> tuple[int, int] | None:
    if not connection.in_transaction:
        raise RuntimeError("Capture transaction required")
    source = connection.execute("SELECT kind,updated_at FROM sources WHERE source_id=? AND device_id=?",
                                (event.source_id, event.device_id)).fetchone()
    if source is None or source[0] != kind or type(source[1]) is not int:
        return None
    now = clock()
    try:
        if now.tzinfo is None or now.utcoffset() is None:
            return None
        received = int(now.timestamp())
        if not 0 <= received <= 2**53 - 1 - _RETENTION:
            return None
        latest = _EPOCH + Fraction(received + 300)
        if any(_instant(value) > latest for value in (event.started_at, event.observed_at)):
            return None
        if event.ended_at is not None and _instant(event.ended_at) > latest:
            return None
    except (ValueError, TypeError, OverflowError, OSError):
        return None
    return source[1], received


def record_sanitized(connection: sqlite3.Connection, event: Event, request: CaptureRequest,
                     payload: dict[str, str | bool | None], source_updated: int, received: int, *,
                     insert: bool = True) -> VisitResult | None:
    """The caller must enforce policy, source, classifier and journal checks."""
    if type(insert) is not bool:
        raise ValueError("Invalid ledger operation")
    if not connection.in_transaction:
        raise RuntimeError("Capture transaction required")
    clean = event.model_dump(mode="json", exclude={"payload"}) | {"payload": payload}
    encoded = json.dumps(clean, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(encoded).digest()
    existing = connection.execute("SELECT e.event_id,e.source_id,e.source_event_key,e.body_hash,e.job_key,j.kind,e.expires_at "
                                  "FROM events e LEFT JOIN jobs j ON j.idempotency_key=e.job_key "
                                  "WHERE e.event_id=? OR (e.source_id=? AND e.source_event_key=?)",
                                  (event.event_id, event.source_id, event.source_event_key)).fetchall()
    if existing:
        if any(type(row[6]) is not int or row[6] <= received for row in existing):
            return None
        if any(not isinstance(row[0], str) or row[4] != "event:" + row[0] or row[5] != "event.normalize.v1"
               for row in existing):
            raise sqlite3.DatabaseError("Event outbox unavailable")
        expected = (event.event_id, event.source_id, event.source_event_key, digest, "event:" + event.event_id, "event.normalize.v1")
        if len(existing) == 1 and existing[0][:6] == expected:
            return "duplicate"
        return "conflict" if event.policy_version == request.policy_version else None
    if not insert or event.policy_version != request.policy_version:
        return None
    policy = connection.execute("SELECT issued_at FROM capture_policy WHERE singleton=1 AND version=?",
                                (event.policy_version,)).fetchone()
    if policy is None or type(policy[0]) is not int or policy[0] < 0:
        return None
    issued = _EPOCH + Fraction(max(policy[0], source_updated))
    if _instant(event.started_at) < issued:
        return None
    key = "event:" + event.event_id
    connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,'pending')", (key, "event.normalize.v1"))
    connection.execute(
        "INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,schema_version,kind,"
        "started_at,ended_at,duration_ms,observed_at,timezone,granularity,quality,policy_version,consent_scope,"
        "payload_json,provenance_json,received_at,expires_at,job_key) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (event.event_id, event.device_id, event.source_id, event.source_event_key, digest, event.schema_version,
         event.kind, event.started_at, event.ended_at, event.duration_ms, event.observed_at, event.timezone,
         event.granularity, event.quality, event.policy_version, event.consent_scope,
         json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
         event.provenance.model_dump_json(), received, received + _RETENTION, key),
    )
    return "accepted"
