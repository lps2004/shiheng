"""Add report revision version and parent id for FR-C-12 recalculation.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-16
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "canteen_reports",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "canteen_reports",
        sa.Column("parent_report_id", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_canteen_reports_parent_report_id",
        "canteen_reports",
        ["parent_report_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_canteen_reports_parent_report_id", table_name="canteen_reports")
    op.drop_column("canteen_reports", "parent_report_id")
    op.drop_column("canteen_reports", "version")