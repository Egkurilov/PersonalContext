"""Recheck snapshot retention and observed clocks before restore publication."""

import math
import sqlite3
import time


def _wall_time() -> float:
    return time.time()


def _monotonic_time() -> float:
    return time.monotonic()


class RestoreExpiryGuard:
    def __init__(self, snapshot: sqlite3.Connection, *, has_contents: bool) -> None:
        self.snapshot, self.has_contents = snapshot, has_contents
        self.wall, self.mono = self._sample()
        try:
            databases = snapshot.execute("PRAGMA database_list").fetchall()
            if (snapshot.in_transaction or not databases or databases[0] != (0, "main", "")
                    or any(name not in ("main", "temp") or path != "" for _, name, path in databases)):
                raise ValueError("Isolated committed snapshot required")
            snapshot.execute("PRAGMA query_only=ON")
            if snapshot.execute("PRAGMA query_only").fetchone() != (1,):
                raise ValueError("Snapshot is writable")
            self._check_expiry(self.wall)
            self.event_expiry = self._minimum("events")
            self.content_expiry = self._minimum("contents") if has_contents else None
            self.schema = snapshot.execute("PRAGMA schema_version").fetchone()
            self.changes = snapshot.total_changes
        except (ValueError, sqlite3.Error):
            raise sqlite3.DatabaseError("Event restore requires deletion reconciliation") from None

    def _minimum(self, table: str) -> int | None:
        if table not in ("events", "contents"):
            raise ValueError("Unsupported table")
        row = self.snapshot.execute(f"SELECT min(expires_at) FROM {table}").fetchone()
        if row is None or (row[0] is not None and type(row[0]) is not int):
            raise ValueError("Invalid expiry")
        return row[0]

    @staticmethod
    def _sample() -> tuple[float, float]:
        try:
            wall, mono = _wall_time(), _monotonic_time()
            if (type(wall) not in (int, float) or type(mono) not in (int, float)
                    or not math.isfinite(wall) or not math.isfinite(mono)
                    or not 0 <= wall <= 2**53 - 1 or not 0 <= mono <= 2**53 - 1):
                raise ValueError("Invalid restore clock")
            return float(wall), float(mono)
        except (OSError, OverflowError, TypeError, ValueError):
            raise sqlite3.DatabaseError("Event restore requires deletion reconciliation") from None

    def _check_expiry(self, now: float) -> None:
        try:
            if self.snapshot.execute("SELECT 1 FROM events WHERE typeof(expires_at)!='integer' OR expires_at<=? LIMIT 1",
                                     (now,)).fetchone():
                raise ValueError("Expired event")
            if self.has_contents and self.snapshot.execute(
                    "SELECT 1 FROM contents WHERE typeof(expires_at)!='integer' OR expires_at<=? LIMIT 1", (now,)).fetchone():
                raise ValueError("Expired content")
        except (ValueError, sqlite3.Error):
            raise sqlite3.DatabaseError("Event restore requires deletion reconciliation") from None

    def check(self) -> None:
        wall, mono = self._sample()
        if (wall < self.wall or mono < self.mono or abs((wall - self.wall) - (mono - self.mono)) > 5):
            raise sqlite3.DatabaseError("Event restore requires deletion reconciliation")
        now = max(wall, self.wall + (mono - self.mono))
        try:
            if (self.snapshot.execute("PRAGMA query_only").fetchone() != (1,)
                    or self.snapshot.execute("PRAGMA schema_version").fetchone() != self.schema
                    or self.snapshot.total_changes != self.changes
                    or any(expiry is not None and expiry <= now for expiry in (self.event_expiry, self.content_expiry))):
                raise ValueError("Snapshot changed or expired")
        except (ValueError, sqlite3.Error):
            raise sqlite3.DatabaseError("Event restore requires deletion reconciliation") from None
