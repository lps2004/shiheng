"""Add publication lock metadata to canteen reports for FR-C-11.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-16
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "canteen_reports",
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "canteen_reports",
        sa.Column("publication_note", sa.String(length=200), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("canteen_reports", "publication_note")
    op.drop_column("canteen_reports", "published_at")