"""preference memory: preference_profiles and feedback_events (P1)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-16 19:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.types.TypeEngine[object]:
    if op.get_bind().dialect.name == "postgresql":
        return postgresql.JSONB(astext_type=sa.Text())
    return sa.JSON()


def upgrade() -> None:
    op.create_table(
        "preference_profiles",
        sa.Column("household_id", sa.String(length=64), nullable=False),
        sa.Column("schema_version", sa.String(length=32), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("payload", _json_type(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("household_id"),
    )
    op.create_table(
        "feedback_events",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("household_id", sa.String(length=64), nullable=False),
        sa.Column("recipe_id", sa.String(length=64), nullable=False),
        sa.Column("signal", sa.String(length=32), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_feedback_events_household_id", "feedback_events", ["household_id"]
    )
    op.create_index("ix_feedback_events_recipe_id", "feedback_events", ["recipe_id"])
    op.create_index("ix_feedback_events_created_at", "feedback_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_feedback_events_created_at", table_name="feedback_events")
    op.drop_index("ix_feedback_events_recipe_id", table_name="feedback_events")
    op.drop_index("ix_feedback_events_household_id", table_name="feedback_events")
    op.drop_table("feedback_events")
    op.drop_table("preference_profiles")