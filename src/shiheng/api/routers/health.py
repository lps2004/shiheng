"""Liveness and database readiness."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text

from shiheng.api.deps import get_database
from shiheng.infrastructure.db import Database

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz(database: Annotated[Database, Depends(get_database)]) -> dict[str, str]:
    try:
        with database.session() as session:
            session.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - exercised only on a broken database
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="database unavailable",
        ) from exc
    return {"status": "ok", "database": "ok"}