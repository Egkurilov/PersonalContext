"""Populate only a temporary synthetic benchmark database."""

import uuid


def seed_events(db, *, live: int, base_id: str) -> None:
    for index in range(live - 1):
        event = str(uuid.uuid4())
        job = "event:" + event
        db.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,'event.normalize.v1','pending')", (job,))
        db.execute(
            "INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,schema_version,kind,"
            "started_at,ended_at,duration_ms,observed_at,timezone,granularity,quality,policy_version,consent_scope,"
            "payload_json,provenance_json,received_at,expires_at,job_key) SELECT ?,device_id,source_id,?,body_hash,"
            "schema_version,kind,started_at,ended_at,duration_ms,observed_at,timezone,granularity,quality,"
            "policy_version,consent_scope,payload_json,provenance_json,received_at,expires_at,? FROM events WHERE event_id=?",
            (event, f"seed-{index}", job, base_id),
        )
