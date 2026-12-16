from __future__ import annotations

import io
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pypdf import PdfReader

from shiheng.application.export_contracts import PDF_MEDIA_TYPE
from shiheng.application.plan_export import PlanExportService
from shiheng.application.planning_service import PlanningService
from shiheng.application.share_service import PlanShareService
from shiheng.catalog.repository import Catalog
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.plan_repository import SqlAlchemyPlanRepository
from shiheng.infrastructure.share_link_repository import SqlAlchemyShareLinkRepository
from shiheng.planning.models import Plan
from shiheng.shared.errors import NotFoundError


@pytest.fixture()
def database() -> Database:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-pdf-", dir=Path("tests")))
    db = Database(f"sqlite:///{temp_dir / 'pdf.db'}")
    db.create_all()
    try:
        yield db
    finally:
        db.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


class _Clock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value


def _pages_text(content: bytes) -> list[str]:
    reader = PdfReader(io.BytesIO(content))
    return [page.extract_text() or "" for page in reader.pages]


def _compact(content: bytes) -> str:
    return "".join("".join(_pages_text(content)).split())


def _table_counts(database: Database) -> tuple[int, int]:
    with sqlite3.connect(database.engine.url.database) as connection:
        plans = connection.execute("SELECT COUNT(*) FROM plans").fetchone()[0]
        shares = connection.execute("SELECT COUNT(*) FROM plan_share_links").fetchone()[0]
    return int(plans), int(shares)


def _stack(
    database: Database, catalog: Catalog
) -> tuple[PlanExportService, PlanningService, PlanShareService]:
    repository = SqlAlchemyPlanRepository(database)
    planning = PlanningService(
        catalog,
        repository,
        default_time_limit_s=2.0,
        solver_workers=4,
    )
    shares = PlanShareService(
        catalog,
        repository,
        SqlAlchemyShareLinkRepository(database),
    )
    export = PlanExportService(catalog, planning, shares)
    return export, planning, shares


def test_export_plan_pdf_complete_a4_and_read_only(
    database: Database, catalog: Catalog
) -> None:
    export, planning, _ = _stack(database, catalog)
    plan = planning.generate("h1", time_limit_s=2.0)
    counts_before = _table_counts(database)

    document = export.export_plan(plan.id)

    assert document.filename == f"shiheng-plan-{plan.id}-v1.pdf"
    assert document.media_type == PDF_MEDIA_TYPE
    assert document.content.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(document.content))
    assert len(reader.pages) >= 2
    for page in reader.pages:
        assert round(float(page.mediabox.width), 2) == 595.28
        assert round(float(page.mediabox.height), 2) == 841.89
    assert reader.metadata is not None
    assert reader.metadata.title == "食衡 家庭周计划 v1"
    assert reader.metadata.author == "食衡"
    assert reader.metadata.subject == "p1-plan-pdf-v1"

    pages = _pages_text(document.content)
    compact = "".join("".join(pages).split())
    assert "家庭：两口之家（2人）" in compact
    assert "周预算：¥500.00" in compact
    assert f"计划编号：{plan.id}" in compact
    assert "版本：v1" in compact
    assert "状态：最优解" in compact
    assert "一周菜单" in compact
    assert "采购清单" in compact
    assert f"计划总成本：¥{plan.total_cost_cny:.2f}" in compact
    assert "预算内：是" in compact
    for day in plan.days:
        assert f"第{day.day}天" in compact
    recipe_names = {catalog.recipe(item.recipe_id).name for day in plan.days for item in day.items}
    for name in sorted(recipe_names):
        assert name in compact
    assert plan.grocery is not None
    for item in plan.grocery.items:
        assert item.name in compact
    assert f"采购合计：¥{plan.grocery.total_cost_cny:.2f}" in compact
    for page_number in range(1, len(pages) + 1):
        assert f"第{page_number}页" in "".join(pages[page_number - 1].split())
    assert "不构成医疗或营养诊疗建议" in compact

    again = export.export_plan(plan.id)
    assert _pages_text(again.content) == pages
    assert _table_counts(database) == counts_before


def test_export_shared_pdf_uses_only_public_projection(
    database: Database, catalog: Catalog
) -> None:
    export, planning, shares = _stack(database, catalog)
    plan: Plan = planning.generate("h1", time_limit_s=2.0)
    link = shares.create(plan.id)
    counts_before = _table_counts(database)

    document = export.export_shared_plan(link.token)

    assert document.filename == "shiheng-shared-plan.pdf"
    assert document.media_type == PDF_MEDIA_TYPE
    assert document.content.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(document.content))
    assert len(reader.pages) >= 2
    assert reader.metadata is not None
    assert reader.metadata.title == "食衡 共享家庭周计划 v1"
    assert reader.metadata.author == "食衡"

    pages = _pages_text(document.content)
    compact = "".join("".join(pages).split())
    assert "食衡·共享家庭周计划" in compact
    assert "计划版本：v1" in compact
    assert f"总成本：¥{plan.total_cost_cny:.2f}" in compact
    assert "共享链接到期时间：" in compact
    assert "一周菜单" in compact
    assert "采购清单" in compact
    recipe_names = {catalog.recipe(item.recipe_id).name for day in plan.days for item in day.items}
    for name in sorted(recipe_names):
        assert name in compact
    assert plan.grocery is not None
    for item in plan.grocery.items:
        assert item.name in compact
    assert f"采购合计：¥{plan.grocery.total_cost_cny:.2f}" in compact
    assert "不构成医疗或营养诊疗建议" in compact

    raw = document.content
    text = "\n".join(pages)
    for forbidden in (
        plan.id,
        link.token,
        link.link.id,
        "h1",
        "两口之家",
        "丈夫",
        "妻子",
        "周预算",
        "预算",
        "过敏原",
        "members",
        "allergies",
    ):
        assert forbidden not in text
    for sensitive_raw in (plan.id.encode(), link.token.encode(), link.link.id.encode()):
        assert sensitive_raw not in raw
    assert _pages_text(export.export_shared_plan(link.token).content) == pages
    assert _table_counts(database) == counts_before


def test_export_shared_pdf_rejects_revoked_unknown_and_expired_uniformly(
    database: Database, catalog: Catalog
) -> None:
    repository = SqlAlchemyPlanRepository(database)
    planning = PlanningService(
        catalog,
        repository,
        default_time_limit_s=2.0,
        solver_workers=4,
    )
    plan = planning.generate("h1", time_limit_s=2.0)
    share_repository = SqlAlchemyShareLinkRepository(database)

    clock = _Clock(datetime(2026, 12, 16, 12, 0, tzinfo=UTC))
    shares = PlanShareService(catalog, repository, share_repository, clock=clock)
    export = PlanExportService(catalog, planning, shares)
    active = shares.create(plan.id, expires_in_days=1)
    assert export.export_shared_plan(active.token).content.startswith(b"%PDF-")

    clock.value = clock.value + timedelta(days=1)
    with pytest.raises(NotFoundError, match="share link unavailable"):
        export.export_shared_plan(active.token)

    live = shares.create(plan.id)
    shares.revoke("h1", live.link.id)
    with pytest.raises(NotFoundError, match="share link unavailable"):
        export.export_shared_plan(live.token)
    with pytest.raises(NotFoundError, match="share link unavailable"):
        export.export_shared_plan("not-a-real-token-xxxxxxxxxxxxxxxx")

    with pytest.raises(NotFoundError, match="unknown plan: missing"):
        export.export_plan("missing")