"""rag: guideline_chunks table with pgvector embedding column

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-16 15:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


class _Vector(sa.types.UserDefinedType[list[float]]):
    cache_ok = True

    def get_col_spec(self, **kw: object) -> str:
        del kw
        return "vector(1024)"


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        embedding_type: sa.types.TypeEngine[object] = _Vector()
    else:
        embedding_type = sa.JSON()
    op.create_table(
        "guideline_chunks",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("section", sa.String(length=120), nullable=False),
        sa.Column("source", sa.String(length=200), nullable=False),
        sa.Column("source_url", sa.String(length=300), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("license", sa.String(length=160), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding_model", sa.String(length=64), nullable=False),
        sa.Column("embedding", embedding_type, nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_guideline_chunks_embedding_model",
        "guideline_chunks",
        ["embedding_model"],
    )
    op.create_index(
        "ix_guideline_chunks_updated_at", "guideline_chunks", ["updated_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_guideline_chunks_updated_at", table_name="guideline_chunks")
    op.drop_index("ix_guideline_chunks_embedding_model", table_name="guideline_chunks")
    op.drop_table("guideline_chunks")