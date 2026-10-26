import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.scoring.infrastructure.models import ScoringResult


def add(session: AsyncSession, result: ScoringResult) -> None:
    session.add(result)


async def latest(session: AsyncSession, application_id: uuid.UUID) -> ScoringResult | None:
    query = (
        select(ScoringResult)
        .where(ScoringResult.application_id == application_id)
        .order_by(ScoringResult.created_at.desc())
        .limit(1)
    )
    return await session.scalar(query)
