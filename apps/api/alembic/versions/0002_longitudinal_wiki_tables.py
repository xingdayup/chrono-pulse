"""Longitudinal temporal knowledge base (Wiki) tables.

Revision ID: 0002_longitudinal_wiki
Revises: 0001_minimal_core
Create Date: 2026-12-30 14:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_longitudinal_wiki"
down_revision: str | Sequence[str] | None = "0001_minimal_core"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "knowledge_entities",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("canonical_name", sa.String(length=256), nullable=False),
        sa.Column("slug", sa.String(length=128), nullable=False),
        sa.Column("aliases", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_knowledge_entities"),
        sa.UniqueConstraint("slug", name="uq_knowledge_entities_slug"),
    )
    op.create_index("ix_knowledge_entities_kind", "knowledge_entities", ["kind"], unique=False)
    op.create_index("ix_knowledge_entities_slug", "knowledge_entities", ["slug"], unique=True)

    op.create_table(
        "knowledge_claims",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("perspective", sa.String(length=32), nullable=False),
        sa.Column("claim_text", sa.Text(), nullable=False),
        sa.Column("metric_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("source_run_id", sa.Integer(), nullable=False),
        sa.Column("source_published_version", sa.Integer(), nullable=False),
        sa.Column("evidence_id", sa.Integer(), nullable=True),
        sa.Column("superseded_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["entity_id"],
            ["knowledge_entities.id"],
            name="fk_knowledge_claims_entity_id_knowledge_entities",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["evidences.id"],
            name="fk_knowledge_claims_evidence_id_evidences",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_run_id"],
            ["research_runs.id"],
            name="fk_knowledge_claims_source_run_id_research_runs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["superseded_by_id"],
            ["knowledge_claims.id"],
            name="fk_knowledge_claims_superseded_by_id_knowledge_claims",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_knowledge_claims"),
    )
    op.create_index(
        "ix_knowledge_claims_entity_status",
        "knowledge_claims",
        ["entity_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_knowledge_claims_source_run",
        "knowledge_claims",
        ["source_run_id"],
        unique=False,
    )

    op.create_table(
        "knowledge_conflicts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("claim_a_id", sa.Integer(), nullable=False),
        sa.Column("claim_b_id", sa.Integer(), nullable=False),
        sa.Column("conflict_type", sa.String(length=32), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("resolved", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["claim_a_id"],
            ["knowledge_claims.id"],
            name="fk_knowledge_conflicts_claim_a_id_knowledge_claims",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["claim_b_id"],
            ["knowledge_claims.id"],
            name="fk_knowledge_conflicts_claim_b_id_knowledge_claims",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["entity_id"],
            ["knowledge_entities.id"],
            name="fk_knowledge_conflicts_entity_id_knowledge_entities",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_knowledge_conflicts"),
    )
    op.create_index(
        "ix_knowledge_conflicts_entity_resolved",
        "knowledge_conflicts",
        ["entity_id", "resolved"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_knowledge_conflicts_entity_resolved", table_name="knowledge_conflicts")
    op.drop_table("knowledge_conflicts")
    op.drop_index("ix_knowledge_claims_source_run", table_name="knowledge_claims")
    op.drop_index("ix_knowledge_claims_entity_status", table_name="knowledge_claims")
    op.drop_table("knowledge_claims")
    op.drop_index("ix_knowledge_entities_slug", table_name="knowledge_entities")
    op.drop_index("ix_knowledge_entities_kind", table_name="knowledge_entities")
    op.drop_table("knowledge_entities")
