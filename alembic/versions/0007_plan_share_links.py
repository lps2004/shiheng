"""plan share links for read-only household plan sharing (P1, FR-H-16)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-16 20:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "plan_share_links",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("household_id", sa.String(length=64), nullable=False),
        sa.Column("plan_id", sa.String(length=64), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_plan_share_links_household_id",
        "plan_share_links",
        ["household_id"],
    )
    op.create_index("ix_plan_share_links_plan_id", "plan_share_links", ["plan_id"])
    op.create_index(
        "ix_plan_share_links_created_at", "plan_share_links", ["created_at"]
    )
    op.create_index(
        "ix_plan_share_links_token_hash",
        "plan_share_links",
        ["token_hash"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_plan_share_links_token_hash", table_name="plan_share_links")
    op.drop_index("ix_plan_share_links_created_at", table_name="plan_share_links")
    op.drop_index("ix_plan_share_links_plan_id", table_name="plan_share_links")
    op.drop_index("ix_plan_share_links_household_id", table_name="plan_share_links")
    op.drop_table("plan_share_links")