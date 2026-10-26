import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.enrichment.infrastructure.models import EnrichmentResult


def add(session: AsyncSession, result: EnrichmentResult) -> None:
    session.add(result)


async def list_for_application(
    session: AsyncSession, application_id: uuid.UUID, since: datetime | None = None
) -> list[EnrichmentResult]:
    query = select(EnrichmentResult).where(EnrichmentResult.application_id == application_id)
    if since is not None:
        query = query.where(EnrichmentResult.fetched_at >= since)
    return list(await session.scalars(query.order_by(EnrichmentResult.fetched_at)))
