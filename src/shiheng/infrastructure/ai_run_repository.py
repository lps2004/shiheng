"""SQLAlchemy adapter for the AIRunRepository port."""

from __future__ import annotations

from typing import Literal, cast

from sqlalchemy import select

from shiheng.ai.contracts import AIRun
from shiheng.application.ports import AIRunRepository
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.orm import AIRunRow

_MAX_RUNS = 200

RunKind = Literal[
    "critique", "explanation", "improvement", "understanding", "rag", "judge", "vision"
]


def _to_run(row: AIRunRow) -> AIRun:
    return AIRun(
        id=row.id,
        plan_id=row.plan_id,
        kind=cast(RunKind, row.kind),
        provider=row.provider,
        model=row.model,
        prompt_version=row.prompt_version,
        latency_ms=row.latency_ms,
        prompt_tokens=row.prompt_tokens,
        completion_tokens=row.completion_tokens,
        source=cast(Literal["llm", "fallback"], row.source),
        fallback_reason=row.fallback_reason,
        output=row.output,
        created_at=row.created_at,
    )


class SqlAlchemyAIRunRepository(AIRunRepository):
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, run: AIRun) -> None:
        row = AIRunRow(
            id=run.id,
            plan_id=run.plan_id,
            kind=run.kind,
            provider=run.provider,
            model=run.model,
            prompt_version=run.prompt_version,
            latency_ms=run.latency_ms,
            prompt_tokens=run.prompt_tokens,
            completion_tokens=run.completion_tokens,
            source=run.source,
            fallback_reason=run.fallback_reason,
            output=run.output,
            created_at=run.created_at,
        )
        with self._database.session() as session:
            session.add(row)
            session.commit()

    def list_by_plan(self, plan_id: str) -> list[AIRun]:
        statement = (
            select(AIRunRow)
            .where(AIRunRow.plan_id == plan_id)
            .order_by(AIRunRow.created_at.desc())
            .limit(_MAX_RUNS)
        )
        with self._database.session() as session:
            rows = session.scalars(statement).all()
        return [_to_run(row) for row in rows]

    def list_recent(self, limit: int = 20) -> list[AIRun]:
        statement = select(AIRunRow).order_by(AIRunRow.created_at.desc()).limit(limit)
        with self._database.session() as session:
            rows = session.scalars(statement).all()
        return [_to_run(row) for row in rows]