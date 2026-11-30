"""Revalidate stored event eligibility inside the final writer transaction."""

import json
import math
import re
import sqlite3
from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from personalcontext.devices.scopes import INGEST
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.privacy.capture_policy import CaptureRequest, allows_capture
from personalcontext.privacy.filters.rules import intersect
from personalcontext.privacy.filters.store import load_filters
from personalcontext.privacy.policy_store import load_policy
from personalcontext.privacy.runtime.clock import policy_time_valid
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.privacy.sanitizer.app import sanitize_app
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.privacy.sanitizer.text import sanitize_text
from personalcontext.privacy.sanitizer.web import sanitize_web


def _payload_allowed(kind: str, payload: str, context: SanitizerContext) -> bool:
    try:
        data = json.loads(payload)
        if not isinstance(data, dict):
            return False
        if kind in ("web_visit", "web_active", "media_play"):
            expected = {"domain", "url", "title"} | ({"foreground"} if kind != "web_visit" else set())
            expected |= {"media_id", "author"} if kind == "media_play" else set()
            if set(data) != expected or (kind != "web_visit" and data["foreground"] is not True):
                return False
            if kind == "media_play" and any(
                data[key] is not None and (not isinstance(data[key], str) or not data[key].strip()
                    or sanitize_text(data[key], limit, allow_multiline=False) != data[key])
                for key, limit in (("media_id", 128), ("author", 512))
            ):
                return False
            if kind == "media_play" and data["media_id"] is not None and not re.fullmatch(r"[A-Za-z0-9_-]+", data["media_id"]):
                return False
            safe = sanitize_web({"url": data["url"], "title": data["title"]}, context)
            return bool(safe and safe.url == data["url"] and safe.title == data["title"]
                        and urlsplit(safe.url).hostname == data["domain"])
        if kind == "app_active" and set(data) == {"app", "title"}:
            app = sanitize_app(data, context)
            return bool(app and app.app == data["app"] and app.title == data["title"])
        if kind in ("idle", "lock"):
            return not data
    except (ValueError, TypeError, KeyError):
        return False
    return False


def _job_allowed(status: object, attempts: object, retry_at: object, lease: object, until: object,
                 token: object, instant: float, phase: str) -> bool:
    if phase == "running":
        return (status == "running" and isinstance(token, str) and bool(token) and lease == token
                and (type(until) is int or type(until) is float) and instant < until <= 2**53 - 1)
    if phase == "failed":
        return (status == "failed" and type(attempts) is int and attempts == 5 and lease is None and until is None
                and (type(retry_at) is int or type(retry_at) is float) and math.isfinite(retry_at) and retry_at >= 0)
    if phase == "pending":
        return (status == "pending" and type(attempts) is int and attempts == 0 and retry_at == 0
                and lease is None and until is None)
    return False


def event_allowed(connection: sqlite3.Connection, gate: DeletionGate, latch: CaptureLatch,
                  event_id: str, token: str | None, context: SanitizerContext, now: datetime, *,
                  phase: Literal["running", "failed", "pending"] = "running") -> bool:
    gate.require_binding(connection)
    row = connection.execute(
        "SELECT e.source_id,e.source_event_key,e.kind,e.policy_version,e.consent_scope,e.payload_json,"
        "e.received_at,e.expires_at,s.kind,s.paused,s.updated_at,d.scope_mask,d.revoked_at,"
        "j.status,j.kind,j.lease_token,j.lease_until,j.attempts,j.retry_at FROM events e "
        "JOIN sources s ON s.source_id=e.source_id AND s.device_id=e.device_id "
        "JOIN devices d ON d.device_id=e.device_id JOIN jobs j ON j.idempotency_key=e.job_key "
        "WHERE e.event_id=? AND e.job_key=?", (event_id, "event:" + event_id),
    ).fetchone()
    if row is None:
        return False
    (source, source_key, kind, version, scope, payload, received, expires, source_kind, paused, updated,
     mask, revoked, status, job_kind, lease_token, lease_until, attempts, retry_at) = row
    try:
        instant = now.timestamp()
        if (now.tzinfo is None or now.utcoffset() is None or not 0 <= instant <= 2**53 - 1
                or type(received) is not int or type(expires) is not int or not received <= instant < expires
                or type(updated) is not int or not 0 <= updated <= received or type(paused) is not int or paused != 0
                or type(mask) is not int or not 1 <= mask <= 7 or not mask & INGEST or revoked is not None
                or (kind, source_kind) not in (("web_visit", "browser"), ("web_active", "browser"), ("media_play", "browser"),
                                               ("app_active", "windows"), ("idle", "windows"), ("lock", "windows"))
                or scope != "metadata" or job_kind != "event.normalize.v1"
                or (phase != "running" and kind in ("idle", "lock"))
                or not _job_allowed(status, attempts, retry_at, lease_token, lease_until, token, instant, phase)
                or gate.blocks_identity(event_id, source, source_key)):
            return False
    except (ValueError, TypeError, OverflowError, OSError):
        return False
    policy, filters = load_policy(connection), load_filters(connection)
    effective = intersect(filters, context) if filters is not None else None
    if policy is None or effective is None or version != policy.version or not isinstance(payload, str):
        return False
    request = CaptureRequest(source, scope, version, context.private, context.sensitivity)
    return (policy_time_valid(latch, policy, now) and allows_capture(policy, request, now)
            and _payload_allowed(kind, payload, effective))
