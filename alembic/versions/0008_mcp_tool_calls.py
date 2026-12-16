"""MCP tool call audit trail (P1 tool service boundary)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-16 21:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mcp_tool_calls",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column("arguments", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("result_summary", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_mcp_tool_calls_tool_name", "mcp_tool_calls", ["tool_name"]
    )
    op.create_index(
        "ix_mcp_tool_calls_created_at", "mcp_tool_calls", ["created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_mcp_tool_calls_created_at", table_name="mcp_tool_calls")
    op.drop_index("ix_mcp_tool_calls_tool_name", table_name="mcp_tool_calls")
    op.drop_table("mcp_tool_calls")