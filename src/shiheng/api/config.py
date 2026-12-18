"""API settings loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from shiheng.ai.retrieval import default_guideline_dir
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
    preference_like_weight: float = 1.0
    preference_dislike_weight: float = -1.0
    preference_too_troublesome_weight: float = -0.5
    preference_unit_cents: int = 50
    llm_base_url: str = "http://localhost:11434/v1"
    llm_model: str = "qwen2.5:7b"
    llm_timeout_s: float = 90.0
    guideline_dir: Path = field(default_factory=default_guideline_dir)
    embedding_base_url: str | None = None
    embedding_model: str = "bge-m3"
    embedding_timeout_s: float = 30.0
    vision_base_url: str = "http://localhost:11434/v1"
    vision_model: str = "qwen2.5vl:7b"
    vision_timeout_s: float = 90.0
    vision_api_key: str = "ollama"
    vision_disable_thinking: bool = False
    vision_confidence_threshold: float = 0.75
    vision_max_image_bytes: int = 5 * 1024 * 1024
    object_storage_backend: str = "disabled"
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "shiheng"
    minio_secret_key: str = "shiheng-minio-secret"
    minio_bucket: str = "shiheng"
    minio_secure: bool = False
    sentry_dsn: str = ""
    sentry_environment: str = "development"
    sentry_release: str | None = None
    sentry_traces_sample_rate: float = 0.0

    @classmethod
    def from_env(cls) -> Settings:
        llm_base_url = os.getenv("SHIHENG_LLM_BASE_URL", "http://localhost:11434/v1")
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
            preference_like_weight=float(os.getenv("SHIHENG_PREF_LIKE_WEIGHT", "1.0")),
            preference_dislike_weight=float(
                os.getenv("SHIHENG_PREF_DISLIKE_WEIGHT", "-1.0")
            ),
            preference_too_troublesome_weight=float(
                os.getenv("SHIHENG_PREF_TOO_TROUBLESOME_WEIGHT", "-0.5")
            ),
            preference_unit_cents=int(os.getenv("SHIHENG_PREFERENCE_UNIT_CENTS", "50")),
            llm_base_url=llm_base_url,
            llm_model=os.getenv("SHIHENG_LLM_MODEL", "qwen2.5:7b"),
            llm_timeout_s=float(os.getenv("SHIHENG_LLM_TIMEOUT_S", "90.0")),
            guideline_dir=Path(
                os.getenv("SHIHENG_GUIDELINE_DIR", str(default_guideline_dir()))
            ),
            embedding_base_url=os.getenv("SHIHENG_EMBEDDING_BASE_URL", llm_base_url),
            embedding_model=os.getenv("SHIHENG_EMBEDDING_MODEL", "bge-m3"),
            embedding_timeout_s=float(os.getenv("SHIHENG_EMBEDDING_TIMEOUT_S", "30.0")),
            vision_base_url=os.getenv("SHIHENG_VISION_BASE_URL", llm_base_url),
            vision_model=os.getenv("SHIHENG_VISION_MODEL", "qwen2.5vl:7b"),
            vision_timeout_s=float(os.getenv("SHIHENG_VISION_TIMEOUT_S", "90.0")),
            vision_api_key=os.getenv("SHIHENG_VISION_API_KEY") or "ollama",
            vision_disable_thinking=_env_bool("SHIHENG_VISION_DISABLE_THINKING", False),
            vision_confidence_threshold=float(
                os.getenv("SHIHENG_VISION_CONFIDENCE_THRESHOLD", "0.75")
            ),
            vision_max_image_bytes=int(
                os.getenv("SHIHENG_VISION_MAX_IMAGE_BYTES", str(5 * 1024 * 1024))
            ),
            object_storage_backend=os.getenv(
                "SHIHENG_OBJECT_STORAGE_BACKEND", "disabled"
            ).strip().lower(),
            minio_endpoint=os.getenv("SHIHENG_MINIO_ENDPOINT", "localhost:9000"),
            minio_access_key=os.getenv("SHIHENG_MINIO_ACCESS_KEY", "shiheng"),
            minio_secret_key=os.getenv(
                "SHIHENG_MINIO_SECRET_KEY", "shiheng-minio-secret"
            ),
            minio_bucket=os.getenv("SHIHENG_MINIO_BUCKET", "shiheng"),
            minio_secure=_env_bool("SHIHENG_MINIO_SECURE", False),
            sentry_dsn=os.getenv("SHIHENG_SENTRY_DSN", "").strip(),
            sentry_environment=(
                os.getenv("SHIHENG_SENTRY_ENVIRONMENT", "development").strip()
                or "development"
            ),
            sentry_release=os.getenv("SHIHENG_SENTRY_RELEASE", "").strip() or None,
            sentry_traces_sample_rate=float(
                os.getenv("SHIHENG_SENTRY_TRACES_SAMPLE_RATE", "0.0")
            ),
        )