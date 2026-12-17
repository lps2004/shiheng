"""inventory photo drafts and confirmed photo lots (P1 FR-H-06)

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.types.TypeEngine[object]:
    if op.get_bind().dialect.name == "postgresql":
        return postgresql.JSONB(astext_type=sa.Text())
    return sa.JSON()


def upgrade() -> None:
    op.create_table(
        "inventory_photo_drafts",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("household_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),
        sa.Column("image_sha256", sa.String(length=64), nullable=False),
        sa.Column("image_mime", sa.String(length=32), nullable=False),
        sa.Column("image_bytes", sa.Integer(), nullable=False),
        sa.Column("payload", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "inventory_lots",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("household_id", sa.String(length=64), nullable=False),
        sa.Column("draft_id", sa.String(length=64), nullable=False),
        sa.Column("food_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("grams", sa.Float(), nullable=False),
        sa.Column("expires_in_days", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_inventory_photo_drafts_household_id",
        "inventory_photo_drafts",
        ["household_id"],
    )
    op.create_index(
        "ix_inventory_photo_drafts_status", "inventory_photo_drafts", ["status"]
    )
    op.create_index(
        "ix_inventory_photo_drafts_image_sha256",
        "inventory_photo_drafts",
        ["image_sha256"],
    )
    op.create_index(
        "ix_inventory_photo_drafts_created_at",
        "inventory_photo_drafts",
        ["created_at"],
    )
    op.create_index("ix_inventory_lots_household_id", "inventory_lots", ["household_id"])
    op.create_index("ix_inventory_lots_draft_id", "inventory_lots", ["draft_id"])
    op.create_index("ix_inventory_lots_food_id", "inventory_lots", ["food_id"])
    op.create_index("ix_inventory_lots_created_at", "inventory_lots", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_inventory_lots_created_at", table_name="inventory_lots")
    op.drop_index("ix_inventory_lots_food_id", table_name="inventory_lots")
    op.drop_index("ix_inventory_lots_draft_id", table_name="inventory_lots")
    op.drop_index("ix_inventory_lots_household_id", table_name="inventory_lots")
    op.drop_table("inventory_lots")
    op.drop_index(
        "ix_inventory_photo_drafts_created_at", table_name="inventory_photo_drafts"
    )
    op.drop_index(
        "ix_inventory_photo_drafts_image_sha256", table_name="inventory_photo_drafts"
    )
    op.drop_index(
        "ix_inventory_photo_drafts_status", table_name="inventory_photo_drafts"
    )
    op.drop_index(
        "ix_inventory_photo_drafts_household_id", table_name="inventory_photo_drafts"
    )
    op.drop_table("inventory_photo_drafts")