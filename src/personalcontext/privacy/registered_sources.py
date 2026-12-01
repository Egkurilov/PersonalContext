"""Validate explicitly selected sources inside a policy-write transaction."""

import sqlite3

from personalcontext.devices.scopes import INGEST, valid_device_id
from personalcontext.privacy.capture_policy import CapturePolicy
from personalcontext.privacy.policy_validation import PolicyDraft


def registered_selection(connection: sqlite3.Connection, draft: PolicyDraft, current: CapturePolicy) -> bool:
    if (not connection.in_transaction or not draft.paused or not draft.allowed
            or draft.denied != current.denied_sources or draft.allowed & draft.denied
            or {source for source, _scope in draft.grants} != draft.allowed):
        return False
    for source in draft.allowed:
        if not valid_device_id(source):
            return False
        row = connection.execute(
            "SELECT s.device_id,s.kind,d.scope_mask,d.revoked_at FROM sources s "
            "JOIN devices d ON d.device_id=s.device_id WHERE s.source_id=?", (source,),
        ).fetchone()
        if (row is None or not valid_device_id(row[0]) or row[1] not in ("browser", "windows")
                or type(row[2]) is not int or not 1 <= row[2] <= 7 or not row[2] & INGEST or row[3] is not None):
            return False
    return True
