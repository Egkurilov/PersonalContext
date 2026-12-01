"""Add bounded event content; no content ingestion is enabled."""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "contents",
        sa.Column("event_id", sa.Text(), sa.ForeignKey("events.event_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("body_hash", sa.LargeBinary(), nullable=False),
        sa.Column("received_at", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=False),
        sa.Column("policy_version", sa.Integer(), nullable=False),
        sa.CheckConstraint("length(CAST(body AS BLOB)) BETWEEN 1 AND 16384"),
        sa.CheckConstraint("typeof(body_hash)='blob' AND length(body_hash)=32"),
        sa.CheckConstraint("typeof(received_at)='integer' AND received_at>=0 AND "
                           "typeof(expires_at)='integer' AND expires_at>received_at AND expires_at-received_at<=2592000"),
        sa.CheckConstraint("typeof(policy_version)='integer' AND policy_version>=1"),
    )
    op.create_index("ix_contents_expiry", "contents", ["expires_at", "event_id"])


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM contents LIMIT 1")).first():
        raise RuntimeError("Cannot discard content; restore a verified backup")
    op.drop_index("ix_contents_expiry", table_name="contents")
    op.drop_table("contents")
