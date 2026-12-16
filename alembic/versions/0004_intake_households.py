"""intake: nullable ai_runs.plan_id and custom_households

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-16 13:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _payload_type() -> sa.types.TypeEngine[object]:
    if op.get_bind().dialect.name == "postgresql":
        return postgresql.JSONB(astext_type=sa.Text())
    return sa.JSON()


def upgrade() -> None:
    with op.batch_alter_table("ai_runs") as batch_op:
        batch_op.alter_column(
            "plan_id",
            existing_type=sa.String(length=64),
            nullable=True,
        )
    op.create_table(
        "custom_households",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("base_household_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("payload", _payload_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_custom_households_base_household_id",
        "custom_households",
        ["base_household_id"],
    )
    op.create_index(
        "ix_custom_households_created_at", "custom_households", ["created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_custom_households_created_at", table_name="custom_households")
    op.drop_index("ix_custom_households_base_household_id", table_name="custom_households")
    op.drop_table("custom_households")
    with op.batch_alter_table("ai_runs") as batch_op:
        batch_op.alter_column(
            "plan_id",
            existing_type=sa.String(length=64),
            nullable=False,
        )