"""FastAPI composition root.

Run locally:
    uvicorn shiheng.api.main:app --reload

Production:
    SHIHENG_DATABASE_URL=postgresql+psycopg://... alembic upgrade head
    uvicorn shiheng.api.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from shiheng.api.config import Settings
from shiheng.api.deps import ApiState
from shiheng.api.errors import install_exception_handlers
from shiheng.api.routers import catalog, health, plans
from shiheng.application.planning_service import PlanningService
from shiheng.catalog.repository import Catalog
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(resolved.database_url)
        if resolved.auto_create_tables:
            database.create_all()
        catalog = Catalog.from_dir(resolved.catalog_dir)
        service = PlanningService(
            catalog,
            SqlAlchemyPlanRepository(database),
            default_time_limit_s=resolved.default_time_limit_s,
            solver_workers=resolved.solver_workers,
        )
        app.state.api_state = ApiState(
            settings=resolved,
            database=database,
            catalog=catalog,
            service=service,
        )
        try:
            yield
        finally:
            database.dispose()

    app = FastAPI(
        title="食衡 API",
        version="0.3.0",
        description="约束驱动膳食规划 API: CP-SAT 硬约束 + 独立 Verifier",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    install_exception_handlers(app)
    app.include_router(health.router)
    app.include_router(catalog.router)
    app.include_router(plans.router)
    return app


app = create_app()