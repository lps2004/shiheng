"""SQLAlchemy adapter for the ShareLinkRepository port."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select

from shiheng.application.share_contracts import ShareLink
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.orm import PlanShareLinkRow


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _to_contract(row: PlanShareLinkRow) -> ShareLink:
    return ShareLink(
        id=row.id,
        plan_id=row.plan_id,
        household_id=row.household_id,
        token_hash=row.token_hash,
        created_at=_as_utc(row.created_at),
        expires_at=_as_utc(row.expires_at),
        revoked_at=_as_utc(row.revoked_at) if row.revoked_at is not None else None,
    )


class SqlAlchemyShareLinkRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, link: ShareLink) -> None:
        row = PlanShareLinkRow(
            id=link.id,
            household_id=link.household_id,
            plan_id=link.plan_id,
            token_hash=link.token_hash,
            created_at=link.created_at,
            expires_at=link.expires_at,
            revoked_at=link.revoked_at,
        )
        with self._database.session() as session:
            session.add(row)
            session.commit()

    def list_by_plan(self, plan_id: str) -> list[ShareLink]:
        statement = (
            select(PlanShareLinkRow)
            .where(PlanShareLinkRow.plan_id == plan_id)
            .order_by(
                PlanShareLinkRow.created_at.desc(),
                PlanShareLinkRow.id.desc(),
            )
        )
        with self._database.session() as session:
            rows = session.scalars(statement).all()
        return [_to_contract(row) for row in rows]

    def get_by_token_hash(self, token_hash: str) -> ShareLink | None:
        statement = select(PlanShareLinkRow).where(
            PlanShareLinkRow.token_hash == token_hash
        )
        with self._database.session() as session:
            row = session.scalars(statement).one_or_none()
        return _to_contract(row) if row is not None else None

    def revoke(
        self, share_id: str, household_id: str, revoked_at: datetime
    ) -> ShareLink | None:
        with self._database.session() as session:
            row = session.get(PlanShareLinkRow, share_id)
            if row is None or row.household_id != household_id:
                return None
            if row.revoked_at is None:
                row.revoked_at = revoked_at
                session.commit()
                session.refresh(row)
            return _to_contract(row)