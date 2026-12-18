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

from shiheng.ai.embeddings import (
    HashingEmbeddingClient,
    OllamaEmbeddingClient,
    ResilientEmbedder,
)
from shiheng.ai.intake import IntakeService
from shiheng.ai.ollama import OllamaChatClient, OpenAICompatibleVisionClient
from shiheng.ai.ports import EmbeddingClient, LLMClient, VisionClient
from shiheng.ai.preference import PreferenceService
from shiheng.ai.preference_contracts import PreferenceWeights
from shiheng.ai.rag import RagService
from shiheng.ai.retrieval import GuidelineIndex
from shiheng.ai.service import PlanInsightService
from shiheng.ai.vision import InventoryPhotoService
from shiheng.api.config import Settings
from shiheng.api.deps import ApiState
from shiheng.api.errors import install_exception_handlers
from shiheng.api.observability import init_sentry
from shiheng.api.routers import (
    ai,
    canteen,
    catalog,
    health,
    intake,
    inventory_photos,
    plans,
    preferences,
    rag,
    share_links,
)
from shiheng.application.canteen_report_export import CanteenReportExportService
from shiheng.application.canteen_report_service import (
    CanteenReportService,
    CanteenTaskManager,
)
from shiheng.application.plan_export import PlanExportService
from shiheng.application.planning_service import PlanningService
from shiheng.application.ports import ObjectStorage
from shiheng.application.share_service import PlanShareService
from shiheng.canteen.catalog import load_canteen_catalogs
from shiheng.catalog.repository import Catalog
from shiheng.infrastructure.ai_run_repository import SqlAlchemyAIRunRepository
from shiheng.infrastructure.canteen_report_repository import (
    SqlAlchemyCanteenReportRepository,
)
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.guideline_repository import SqlAlchemyGuidelineRepository
from shiheng.infrastructure.household_repository import SqlAlchemyHouseholdRepository
from shiheng.infrastructure.inventory_photo_repository import (
    SqlAlchemyInventoryPhotoRepository,
)
from shiheng.infrastructure.object_storage import MinioObjectStorage
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository
from shiheng.infrastructure.preference_repository import SqlAlchemyPreferenceRepository
from shiheng.infrastructure.share_link_repository import SqlAlchemyShareLinkRepository


def _resolve_object_storage(
    settings: Settings,
    injected: ObjectStorage | None,
) -> ObjectStorage | None:
    if injected is not None:
        return injected
    backend = settings.object_storage_backend.strip().lower()
    if backend in {"", "disabled", "none"}:
        return None
    if backend != "minio":
        raise ValueError(f"unsupported object storage backend: {backend}")
    storage = MinioObjectStorage(
        endpoint=settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        bucket=settings.minio_bucket,
        secure=settings.minio_secure,
    )
    storage.ensure_bucket(attempts=20, delay_s=0.5)
    return storage


def create_app(
    settings: Settings | None = None,
    llm: LLMClient | None = None,
    embedder: EmbeddingClient | None = None,
    vision: VisionClient | None = None,
    object_storage: ObjectStorage | None = None,
) -> FastAPI:
    resolved = settings or Settings.from_env()
    init_sentry(resolved)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(resolved.database_url)
        if resolved.auto_create_tables:
            database.create_all()
        catalog = Catalog.from_dir(resolved.catalog_dir)
        plan_repository = SqlAlchemyPlanRepository(database)
        preference_repository = SqlAlchemyPreferenceRepository(database)
        preference_service = PreferenceService(
            catalog,
            preference_repository,
            weights=PreferenceWeights(
                like=resolved.preference_like_weight,
                dislike=resolved.preference_dislike_weight,
                too_troublesome=resolved.preference_too_troublesome_weight,
            ),
            preference_unit_cents=resolved.preference_unit_cents,
        )
        service = PlanningService(
            catalog,
            plan_repository,
            default_time_limit_s=resolved.default_time_limit_s,
            solver_workers=resolved.solver_workers,
            preference_provider=preference_service,
            preference_unit_cents=resolved.preference_unit_cents,
        )
        share_service = PlanShareService(
            catalog,
            plan_repository,
            SqlAlchemyShareLinkRepository(database),
        )
        export_service = PlanExportService(catalog, service, share_service)
        llm_client = llm or OllamaChatClient(
            base_url=resolved.llm_base_url,
            model=resolved.llm_model,
            timeout_s=resolved.llm_timeout_s,
        )
        ai_run_repository = SqlAlchemyAIRunRepository(database)
        insights = PlanInsightService(
            catalog,
            plan_repository,
            ai_run_repository,
            llm_client,
            service,
        )
        intake_service = IntakeService(
            catalog,
            SqlAlchemyHouseholdRepository(database),
            ai_run_repository,
            llm_client,
        )
        intake_service.load_persisted_households()
        vision_client = vision or OpenAICompatibleVisionClient(
            base_url=resolved.vision_base_url,
            model=resolved.vision_model,
            timeout_s=resolved.vision_timeout_s,
            api_key=resolved.vision_api_key,
            disable_thinking=resolved.vision_disable_thinking,
        )
        inventory_photo_service = InventoryPhotoService(
            catalog,
            SqlAlchemyInventoryPhotoRepository(database),
            ai_run_repository,
            vision_client,
            confidence_threshold=resolved.vision_confidence_threshold,
            max_image_bytes=resolved.vision_max_image_bytes,
            object_storage=_resolve_object_storage(resolved, object_storage),
        )
        inventory_photo_service.load_persisted_inventory()
        canteen_catalogs = load_canteen_catalogs(
            resolved.canteen_dir, resolved.catalog_dir
        )
        canteen_repository = SqlAlchemyCanteenReportRepository(database)
        canteen_services = {
            canteen_id: CanteenReportService(
                catalog,
                canteen_repository,
                default_time_limit_s=resolved.default_time_limit_s,
                solver_workers=resolved.solver_workers,
            )
            for canteen_id, catalog in canteen_catalogs.items()
        }
        canteen_tasks = CanteenTaskManager(services=canteen_services)
        canteen_exports = {
            canteen_id: CanteenReportExportService(service)
            for canteen_id, service in canteen_services.items()
        }
        if embedder is not None:
            resolved_embedder = embedder
        elif llm is not None:
            # Test/offline injection: never call a real embedding server.
            resolved_embedder = HashingEmbeddingClient()
        else:
            resolved_embedder = ResilientEmbedder(
                OllamaEmbeddingClient(
                    base_url=resolved.embedding_base_url or resolved.llm_base_url,
                    model=resolved.embedding_model,
                    timeout_s=resolved.embedding_timeout_s,
                ),
                HashingEmbeddingClient(),
            )
        guideline_index = GuidelineIndex(
            SqlAlchemyGuidelineRepository(database),
            resolved_embedder,
            resolved.guideline_dir,
        )
        guideline_index.ensure_index()
        rag_service = RagService(
            llm=llm_client,
            index=guideline_index,
            runs=ai_run_repository,
        )
        app.state.api_state = ApiState(
            settings=resolved,
            database=database,
            catalog=catalog,
            service=service,
            insights=insights,
            intake=intake_service,
            preference=preference_service,
            share=share_service,
            export=export_service,
            canteen_catalogs=canteen_catalogs,
            canteen_services=canteen_services,
            canteen_exports=canteen_exports,
            canteen_tasks=canteen_tasks,
            rag=rag_service,
            inventory_photos=inventory_photo_service,
        )
        try:
            yield
        finally:
            canteen_tasks.shutdown()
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
    app.include_router(ai.router)
    app.include_router(intake.router)
    app.include_router(preferences.router)
    app.include_router(share_links.router)
    app.include_router(canteen.router)
    app.include_router(rag.router)
    app.include_router(inventory_photos.router)
    return app


app = create_app()