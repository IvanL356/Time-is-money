"""Запросы к таблицам компаний. Каждый запрос к компании ограничен участником (company_members):
второй рубеж изоляции после проверки в api, третий — внешние ключи в БД."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.companies.infrastructure.models import Company, CompanyFinance, CompanyMember


async def list_for_member(session: AsyncSession, user_id: uuid.UUID) -> list[tuple[Company, CompanyMember]]:
    query = (
        select(Company, CompanyMember)
        .join(CompanyMember, CompanyMember.company_id == Company.id)
        .where(CompanyMember.user_id == user_id)
        .order_by(Company.name)
    )
    return [(company, member) for company, member in await session.execute(query)]


async def inn_exists(session: AsyncSession, inn: str, exclude_id: uuid.UUID | None = None) -> bool:
    """Есть ли в банке компания с таким ИНН — без проверки доступа: ИНН уникален на всех."""
    query = select(Company.id).where(Company.inn == inn)
    if exclude_id:
        query = query.where(Company.id != exclude_id)
    return await session.scalar(query.limit(1)) is not None


async def get(session: AsyncSession, company_id: uuid.UUID) -> Company | None:
    return await session.get(Company, company_id)


async def get_membership(
    session: AsyncSession, company_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[Company, CompanyMember] | None:
    query = (
        select(Company, CompanyMember)
        .join(CompanyMember, CompanyMember.company_id == Company.id)
        .where(Company.id == company_id, CompanyMember.user_id == user_id)
    )
    row = (await session.execute(query)).first()
    return (row[0], row[1]) if row else None


async def name_taken(
    session: AsyncSession, user_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None
) -> bool:
    """Есть ли у пользователя (среди его компаний) компания с таким названием."""
    query = (
        select(Company.id)
        .join(CompanyMember, CompanyMember.company_id == Company.id)
        .where(CompanyMember.user_id == user_id, Company.name == name)
    )
    if exclude_id:
        query = query.where(Company.id != exclude_id)
    return await session.scalar(query.limit(1)) is not None


def add(session: AsyncSession, company: Company, owner: CompanyMember) -> None:
    session.add_all([company, owner])


async def delete(session: AsyncSession, company: Company) -> None:
    await session.delete(company)


async def list_finances(session: AsyncSession, company_id: uuid.UUID, months: int) -> list[CompanyFinance]:
    """Последние `months` месяцев, по которым есть данные, — от старого к новому."""
    query = (
        select(CompanyFinance)
        .where(CompanyFinance.company_id == company_id)
        .order_by(CompanyFinance.month.desc())
        .limit(months)
    )
    return list(reversed(list(await session.scalars(query))))


async def member_user_ids(session: AsyncSession, company_id: uuid.UUID) -> list[uuid.UUID]:
    query = select(CompanyMember.user_id).where(CompanyMember.company_id == company_id)
    return list(await session.scalars(query.order_by(CompanyMember.user_id)))
