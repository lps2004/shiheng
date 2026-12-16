"""create canteen_reports

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-16 10:30:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _payload_type() -> sa.types.TypeEngine[object]:
    if op.get_bind().dialect.name == "postgresql":
        return postgresql.JSONB(astext_type=sa.Text())
    return sa.JSON()


def upgrade() -> None:
    op.create_table(
        "canteen_reports",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("canteen_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("total_cost_cents", sa.Integer(), nullable=True),
        sa.Column("total_budget_cents", sa.Integer(), nullable=True),
        sa.Column("budget_utilization", sa.Float(), nullable=True),
        sa.Column("nutrition_pass_rate", sa.Float(), nullable=True),
        sa.Column("payload", _payload_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_canteen_reports_canteen_id", "canteen_reports", ["canteen_id"])
    op.create_index("ix_canteen_reports_created_at", "canteen_reports", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_canteen_reports_created_at", table_name="canteen_reports")
    op.drop_index("ix_canteen_reports_canteen_id", table_name="canteen_reports")
    op.drop_table("canteen_reports")