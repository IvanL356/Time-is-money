"""Запросы к таблицам компаний. Компании общие для всех гостей и только читаются."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.companies.infrastructure.models import Company, CompanyFinance


async def list_all(session: AsyncSession) -> list[Company]:
    return list(await session.scalars(select(Company).order_by(Company.name)))


async def get_by_id(session: AsyncSession, company_id: uuid.UUID) -> Company | None:
    return await session.get(Company, company_id)


async def get_by_slug(session: AsyncSession, slug: str) -> Company | None:
    return await session.scalar(select(Company).where(Company.slug == slug))


async def list_finances(session: AsyncSession, company_id: uuid.UUID, months: int) -> list[CompanyFinance]:
    """Последние `months` месяцев, по которым есть данные, — от старого к новому."""
    query = (
        select(CompanyFinance)
        .where(CompanyFinance.company_id == company_id)
        .order_by(CompanyFinance.month.desc())
        .limit(months)
    )
    return list(reversed(list(await session.scalars(query))))
