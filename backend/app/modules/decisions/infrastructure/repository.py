import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.decisions.infrastructure.models import CreditDecision


def add(session: AsyncSession, decision: CreditDecision) -> None:
    session.add(decision)


async def list_for_application(session: AsyncSession, application_id: uuid.UUID) -> list[CreditDecision]:
    query = select(CreditDecision).where(CreditDecision.application_id == application_id)
    return list(await session.scalars(query.order_by(CreditDecision.created_at)))


async def latest(session: AsyncSession, application_id: uuid.UUID) -> CreditDecision | None:
    query = (
        select(CreditDecision)
        .where(CreditDecision.application_id == application_id)
        .order_by(CreditDecision.created_at.desc())
        .limit(1)
    )
    return await session.scalar(query)


async def get(session: AsyncSession, decision_id: uuid.UUID) -> CreditDecision | None:
    return await session.get(CreditDecision, decision_id)
