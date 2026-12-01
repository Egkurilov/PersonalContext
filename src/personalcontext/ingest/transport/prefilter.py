"""Select structurally valid, consented events before trusted classification."""

import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime

from pydantic import ValidationError

from personalcontext.contracts.ingest_result import ItemCode
from personalcontext.ingest.active.model import WebActive
from personalcontext.ingest.browser.ledger.current_policy import current_request
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.ingest.media.model import MediaPlay
from personalcontext.ingest.transport.body import MAX_BODY_BYTES, BodyLimitExceeded
from personalcontext.ingest.transport.sanitize_candidate import sanitize_candidate
from personalcontext.ingest.transport.stream import CapturePaused
from personalcontext.ingest.visit.model import WebVisit
from personalcontext.ingest.windows.model import AppActive
from personalcontext.ingest.windows.state import WindowsState
from personalcontext.privacy.capture_policy import CaptureRequest
from personalcontext.privacy.filters.store import load_filters
from personalcontext.privacy.policy_store import load_policy
from personalcontext.privacy.runtime.authorization import device_policy_allows
from personalcontext.privacy.runtime.clock import policy_time_valid
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.privacy.sanitizer.rules import SanitizerContext, valid_context


def prepare_authorized(connection: sqlite3.Connection, values: list[object], *, token: str, device_id: str,
                       origin: object, latch: CaptureLatch, ticket: int, gate: DeletionGate,
                       classifier: Callable[[str, object, bytes], object]) -> tuple[list[int], bytes, SanitizerContext | None, list[ItemCode | None]]:
    """Precheck only; independent classification and final commit checks remain mandatory."""
    with gate.hold():
        return _prepare_locked(connection, values, token=token, device_id=device_id, origin=origin,
                               latch=latch, ticket=ticket, gate=gate, classifier=classifier)


def _prepare_locked(connection: sqlite3.Connection, values: list[object], *, token: str, device_id: str,
                    origin: object, latch: CaptureLatch, ticket: int, gate: DeletionGate,
                    classifier: Callable[[str, object, bytes], object]) -> tuple[list[int], bytes, SanitizerContext | None, list[ItemCode | None]]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        gate.require_binding(connection)
        rules = load_filters(connection)
        if rules is None:
            raise RuntimeError("Privacy filters unavailable")
        indices, encoded = [], []
        codes: list[ItemCode | None] = ["not_permitted"] * len(values)
        for index, value in enumerate(values):
            if not latch.allows(ticket):
                raise CapturePaused("Capture paused")
            try:
                if type(value) is not dict:
                    codes[index] = "invalid_event"
                    continue
                event: WebVisit | WebActive | MediaPlay | AppActive | WindowsState
                if value.get("kind") == "media_play":
                    event = MediaPlay.model_validate(value)
                elif value.get("kind") == "web_active":
                    event = WebActive.model_validate(value)
                elif value.get("kind") == "app_active":
                    event = AppActive.model_validate(value)
                elif value.get("kind") in ("idle", "lock"):
                    event = WindowsState.model_validate(value)
                else:
                    event = WebVisit.model_validate(value)
                if event.device_id != device_id:
                    continue
            except (ValidationError, ValueError, TypeError, UnicodeError):
                codes[index] = "invalid_event"
                continue
            if gate.blocks(event):
                continue
            kind = "windows" if isinstance(event, (AppActive, WindowsState)) else "browser"
            row = connection.execute("SELECT kind FROM sources WHERE source_id=? AND device_id=?",
                                     (event.source_id, device_id)).fetchone()
            if row != (kind,):
                continue
            request = CaptureRequest(event.source_id, event.consent_scope, event.policy_version, False, "ordinary")
            current = current_request(connection, request)
            if current is not None and device_policy_allows(connection, token=token, device_id=device_id,
                    request=current, latch=latch, origin=origin, clock=lambda: datetime.now(UTC)):
                safe = sanitize_candidate(event, rules)
                if safe is not None:
                    try:
                        item = json.dumps(safe, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
                    except (ValueError, TypeError, UnicodeError):
                        continue
                    indices.append(index)
                    codes[index] = None
                    encoded.append(item)
        if not latch.allows(ticket):
            raise CapturePaused("Capture paused")
        body = b"[" + b",".join(encoded) + b"]"
        if len(body) > MAX_BODY_BYTES:
            raise BodyLimitExceeded("ingest body exceeds limit")
        if not indices:
            return [], body, None, codes

        def require_live_policy() -> None:
            policy = load_policy(connection)
            if policy is None:
                raise RuntimeError("Privacy policy unavailable")
            if policy.paused:
                latch.pause()
                raise CapturePaused("Capture paused")
            if not policy_time_valid(latch, policy, datetime.now(UTC)):
                raise CapturePaused("Capture paused")
        with latch.commit_window():
            if not latch.allows(ticket):
                raise CapturePaused("Capture paused")
            require_live_policy()
            context = classifier(device_id, origin, body)
            require_live_policy()
            if not latch.allows(ticket):
                raise CapturePaused("Capture paused")
        return indices, body, context if isinstance(context, SanitizerContext) and valid_context(context) else None, codes
    finally:
        connection.rollback()
