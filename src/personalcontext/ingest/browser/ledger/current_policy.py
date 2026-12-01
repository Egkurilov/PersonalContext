"""Resolve the current policy for an authorized duplicate-only retry."""

import sqlite3
from dataclasses import replace

from personalcontext.privacy.capture_policy import CaptureRequest


def current_request(connection: sqlite3.Connection, request: CaptureRequest) -> CaptureRequest | None:
    if not connection.in_transaction:
        return None
    row = connection.execute("SELECT version FROM capture_policy WHERE singleton=1").fetchone()
    if row is None or type(row[0]) is not int or not request.policy_version <= row[0] < 2**53:
        return None
    return replace(request, policy_version=row[0])
