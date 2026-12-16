"""SQLAlchemy adapter for append-only MCP tool audit records."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select

from shiheng.ai.tools.contracts import ToolCallRecord
from shiheng.application.ports import ToolAuditRepository
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.orm import McpToolCallRow


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class SqlAlchemyToolAuditRepository(ToolAuditRepository):
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, record: ToolCallRecord) -> None:
        row = McpToolCallRow(
            id=record.id,
            tool_name=record.tool_name,
            arguments=record.arguments,
            status=record.status,
            error_code=record.error_code,
            latency_ms=record.latency_ms,
            result_summary=record.result_summary,
            created_at=record.created_at,
        )
        with self._database.session() as session:
            session.add(row)
            session.commit()

    def list_recent(self, *, limit: int = 50) -> list[ToolCallRecord]:
        statement = (
            select(McpToolCallRow)
            .order_by(McpToolCallRow.created_at.desc(), McpToolCallRow.id.desc())
            .limit(limit)
        )
        with self._database.session() as session:
            rows = session.scalars(statement).all()
        return [
            ToolCallRecord.model_validate(
                {
                    "id": row.id,
                    "tool_name": row.tool_name,
                    "arguments": dict(row.arguments),
                    "status": row.status,
                    "error_code": row.error_code,
                    "latency_ms": row.latency_ms,
                    "result_summary": (
                        dict(row.result_summary)
                        if row.result_summary is not None
                        else None
                    ),
                    "created_at": _as_utc(row.created_at),
                }
            )
            for row in rows
        ]