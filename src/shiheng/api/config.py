"""API settings loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from shiheng.catalog.repository import default_fixture_dir


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./shiheng.db"
    catalog_dir: Path = field(default_factory=default_fixture_dir)
    canteen_dir: Path | None = None
    auto_create_tables: bool = True
    default_time_limit_s: float = 5.0
    solver_workers: int = 8
    llm_base_url: str = "http://localhost:11434/v1"
    llm_model: str = "qwen2.5:7b"
    llm_timeout_s: float = 90.0

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            database_url=os.getenv("SHIHENG_DATABASE_URL", "sqlite:///./shiheng.db"),
            catalog_dir=Path(
                os.getenv("SHIHENG_CATALOG_DIR", str(default_fixture_dir()))
            ),
            canteen_dir=(
                Path(os.environ["SHIHENG_CANTEEN_DIR"])
                if os.getenv("SHIHENG_CANTEEN_DIR")
                else None
            ),
            auto_create_tables=_env_bool("SHIHENG_AUTO_CREATE_TABLES", True),
            default_time_limit_s=float(os.getenv("SHIHENG_TIME_LIMIT_S", "5.0")),
            solver_workers=int(os.getenv("SHIHENG_SOLVER_WORKERS", "8")),
            llm_base_url=os.getenv(
                "SHIHENG_LLM_BASE_URL", "http://localhost:11434/v1"
            ),
            llm_model=os.getenv("SHIHENG_LLM_MODEL", "qwen2.5:7b"),
            llm_timeout_s=float(os.getenv("SHIHENG_LLM_TIMEOUT_S", "90.0")),
        )