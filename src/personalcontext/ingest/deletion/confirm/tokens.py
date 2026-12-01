"""Bounded, process-local, one-use capabilities for an owner deletion preview."""

import hmac
import math
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from personalcontext.auth.owner_sessions import _digest
from personalcontext.ingest.deletion.preview.snapshot import PreviewSnapshot, Scope


@dataclass(frozen=True, repr=False)
class _Entry:
    session: bytes
    event_id: str
    snapshot: PreviewSnapshot
    deadline: float


class ConfirmationTokens:
    def __init__(self, *, clock: Callable[[], float] = time.monotonic, limit: int = 128,
                 lifetime: float = 120) -> None:
        self._clock, self._limit, self._lifetime = clock, limit, lifetime
        self._entries: dict[bytes, _Entry] = {}
        self._lock = threading.Lock()
        self._last: float | None = None

    def _prune(self) -> float:
        now = self._clock()
        if not math.isfinite(now) or (self._last is not None and now < self._last):
            self._entries.clear()
            raise RuntimeError("Confirmation unavailable")
        self._last = now
        self._entries = {key: entry for key, entry in self._entries.items() if entry.deadline > now}
        return now

    def issue(self, session: object, event_id: str, snapshot: PreviewSnapshot) -> str:
        session_hash = _digest(session)
        if session_hash is None:
            raise ValueError("Invalid session")
        with self._lock:
            now = self._prune()
            if len(self._entries) >= self._limit:
                raise RuntimeError("Confirmation unavailable")
            for _ in range(4):
                token = secrets.token_urlsafe(32)
                key = _digest(token)
                if key is not None and key not in self._entries:
                    self._entries[key] = _Entry(session_hash, event_id, snapshot, now + self._lifetime)
                    return token
            raise RuntimeError("Confirmation unavailable")

    def consume(self, token: object, session: object, event_id: str, scope: Scope,
                counts: dict[str, int]) -> PreviewSnapshot | None:
        key, session_hash = _digest(token), _digest(session)
        if key is None:
            return None
        with self._lock:
            self._prune()
            entry = self._entries.pop(key, None)
        if (entry is None or session_hash is None or not hmac.compare_digest(entry.session, session_hash)
                or entry.event_id != event_id or entry.snapshot.value != {"scope": scope, **counts}):
            return None
        return entry.snapshot
