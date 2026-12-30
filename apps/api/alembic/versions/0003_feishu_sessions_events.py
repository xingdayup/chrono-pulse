"""Feishu clarification sessions and inbound event deduplication tables.

Revision ID: 0003_feishu_sessions_events
Revises: 0002_longitudinal_wiki
Create Date: 2026-12-30 14:45:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_feishu_sessions_events"
down_revision: str | Sequence[str] | None = "0002_longitudinal_wiki"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "feishu_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("chat_id", sa.String(length=128), nullable=False),
        sa.Column("chat_type", sa.String(length=32), nullable=False),
        sa.Column("user_open_id", sa.String(length=128), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("turns_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("presearch_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("round_count", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["research_runs.id"],
            name="fk_feishu_sessions_run_id_research_runs",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_feishu_sessions"),
    )
    op.create_index(
        "ix_feishu_sessions_chat_user_state",
        "feishu_sessions",
        ["chat_id", "user_open_id", "state"],
        unique=False,
    )

    op.create_table(
        "inbound_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("event_key", sa.String(length=160), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_inbound_events"),
        sa.UniqueConstraint("source", "event_key", name="uq_inbound_events_source_key"),
    )


def downgrade() -> None:
    op.drop_table("inbound_events")
    op.drop_index("ix_feishu_sessions_chat_user_state", table_name="feishu_sessions")
    op.drop_table("feishu_sessions")
