"""Add payload-free deletion and recovery audit categories."""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

_BASE = ("'owner_bootstrap','owner_login','owner_logout','pairing_issue','device_enroll','device_revoke',"
         "'policy_update','policy_pause','restore','source_create','source_pause','source_resume',"
         "'owner_session_rotate','private_config_update','mcp_issue','mcp_revoke',"
         "'private_listener_attempt','private_listener_stop'")


def _rebuild(include_deletion: bool) -> None:
    op.drop_index("ix_security_audit_time", table_name="security_audit")
    op.rename_table("security_audit", "security_audit_old")
    events = _BASE + (",'event_delete','deletion_recovery'" if include_deletion else "")
    op.create_table("security_audit", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("event_type", sa.Text(), nullable=False), sa.Column("actor", sa.Text(), nullable=False),
                    sa.Column("status", sa.Text(), nullable=False), sa.Column("occurred_at", sa.Integer(), nullable=False),
                    sa.Column("correlation_id", sa.Text(), nullable=False, unique=True),
                    sa.CheckConstraint(f"event_type IN ({events})"),
                    sa.CheckConstraint("actor IN ('owner','device','local','system','anonymous')"),
                    sa.CheckConstraint("status IN ('success','denied')"),
                    sa.CheckConstraint("typeof(occurred_at) = 'integer' AND occurred_at >= 0"),
                    sa.CheckConstraint("length(correlation_id) = 36"))
    op.execute("INSERT INTO security_audit SELECT id,event_type,actor,status,occurred_at,correlation_id FROM security_audit_old")
    op.drop_table("security_audit_old")
    op.create_index("ix_security_audit_time", "security_audit", ["occurred_at", "id"])


def upgrade() -> None:
    _rebuild(True)


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM security_audit WHERE event_type IN "
                                     "('event_delete','deletion_recovery') LIMIT 1")).first():
        raise RuntimeError("Cannot discard deletion audit history; restore backup instead")
    _rebuild(False)
