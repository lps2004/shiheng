"""SQLAlchemy adapter for guideline chunks with pgvector cosine search."""

from __future__ import annotations

import math
from datetime import UTC, datetime

from sqlalchemy import bindparam, delete, select, text

from shiheng.ai.retrieval_contracts import GuidelineChunk
from shiheng.application.ports import GuidelineRepository
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.orm import GuidelineChunkRow
from shiheng.infrastructure.pgvector import VectorType


def _cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm_left = math.sqrt(sum(a * a for a in left))
    norm_right = math.sqrt(sum(b * b for b in right))
    if norm_left == 0.0 or norm_right == 0.0:
        return 0.0
    return dot / (norm_left * norm_right)


def _row_to_chunk(row: GuidelineChunkRow) -> GuidelineChunk:
    return GuidelineChunk(
        id=row.id,
        title=row.title,
        section=row.section,
        source=row.source,
        source_url=row.source_url,
        version=row.version,
        license=row.license,
        tags=list(row.tags),
        text=row.text,
    )


class SqlAlchemyGuidelineRepository(GuidelineRepository):
    def __init__(self, database: Database) -> None:
        self._database = database
        self._is_postgres = database.engine.dialect.name == "postgresql"

    def replace_all(
        self,
        chunks: list[GuidelineChunk],
        embeddings: list[list[float]],
        model: str,
    ) -> None:
        now = datetime.now(UTC)
        rows = [
            GuidelineChunkRow(
                id=chunk.id,
                title=chunk.title,
                section=chunk.section,
                source=chunk.source,
                source_url=chunk.source_url,
                version=chunk.version,
                license=chunk.license,
                tags=list(chunk.tags),
                text=chunk.text,
                embedding_model=model,
                embedding=list(embedding),
                updated_at=now,
            )
            for chunk, embedding in zip(chunks, embeddings, strict=True)
        ]
        with self._database.session() as session:
            session.execute(delete(GuidelineChunkRow))
            session.add_all(rows)
            session.commit()

    def list_chunks(self) -> list[GuidelineChunk]:
        with self._database.session() as session:
            rows = session.scalars(
                select(GuidelineChunkRow).order_by(GuidelineChunkRow.id)
            ).all()
        return [_row_to_chunk(row) for row in rows]

    def embedding_models(self) -> set[str]:
        with self._database.session() as session:
            models = session.scalars(select(GuidelineChunkRow.embedding_model).distinct()).all()
        return set(models)

    def vector_search(
        self,
        query_embedding: list[float],
        model: str,
        limit: int,
    ) -> list[tuple[str, float]]:
        """Return ``(chunk_id, cosine_distance)`` ordered by ascending distance."""
        if self._is_postgres:
            statement = text(
                "SELECT id, embedding <=> :q AS distance FROM guideline_chunks "
                "WHERE embedding_model = :model AND embedding IS NOT NULL "
                "ORDER BY embedding <=> :q LIMIT :limit"
            ).bindparams(bindparam("q", type_=VectorType()))
            with self._database.session() as session:
                rows = session.execute(
                    statement,
                    {"q": query_embedding, "model": model, "limit": limit},
                ).all()
            return [
                (str(row[0]), float(row[1])) for row in rows if row[1] is not None
            ]
        with self._database.session() as session:
            rows = session.execute(
                select(GuidelineChunkRow.id, GuidelineChunkRow.embedding).where(
                    GuidelineChunkRow.embedding_model == model
                )
            ).all()
        scored: list[tuple[str, float]] = []
        for chunk_id, embedding in rows:
            if not embedding:
                continue
            similarity = _cosine(query_embedding, [float(value) for value in embedding])
            scored.append((str(chunk_id), 1.0 - similarity))
        scored.sort(key=lambda item: item[1])
        return scored[:limit]