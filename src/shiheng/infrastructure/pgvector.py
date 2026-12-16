"""Minimal pgvector column type so the app does not need the pgvector Python package."""

from __future__ import annotations

from typing import Any

from sqlalchemy.engine import Dialect
from sqlalchemy.types import UserDefinedType


class VectorType(UserDefinedType[list[float]]):
    """PostgreSQL ``vector(1024)`` column; bind/read as ``[f1,f2,...]`` text."""

    cache_ok = True

    def __init__(self, dim: int = 1024) -> None:
        self.dim = dim

    def get_col_spec(self, **kw: Any) -> str:
        del kw
        return f"vector({self.dim})"

    def bind_processor(self, dialect: Dialect) -> Any:
        if dialect.name != "postgresql":
            return None

        def process(value: list[float] | None) -> str | None:
            if value is None:
                return None
            return "[" + ",".join(f"{float(item):.7f}" for item in value) + "]"

        return process

    def result_processor(self, dialect: Dialect, coltype: Any) -> Any:
        if dialect.name != "postgresql":
            return None

        def process(value: Any) -> list[float] | None:
            if value is None or isinstance(value, list):
                return value if isinstance(value, list) else None
            raw = str(value).strip()
            if raw.startswith("[") and raw.endswith("]"):
                raw = raw[1:-1]
            return [float(item) for item in raw.split(",") if item.strip()]

        return process