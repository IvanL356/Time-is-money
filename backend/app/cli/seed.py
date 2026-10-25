"""Демо-данные для своей локальной базы: python -m app.cli.seed

Каталог кредитов (БД catalog) и демо-компании с показателями (БД core) — те же, что во фронтенде.
На общей базе команды каталог и показатели ведёт Data — туда демо не заливаем.
"""

import asyncio
import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import CatalogSessionFactory, CoreSessionFactory, catalog_engine, core_engine
from app.modules.catalog.infrastructure.models import CreditProduct
from app.modules.catalog.infrastructure.seed_data import CREDIT_PRODUCTS
from app.modules.companies.domain.rules import calc_pmkm
from app.modules.companies.infrastructure.models import Company, CompanyFinance
from app.modules.companies.infrastructure.seed_data import DEMO_COMPANIES


async def seed_credit_products(session: AsyncSession) -> int:
    """Upsert по slug: повторный запуск обновляет условия, а не дублирует продукты.
    Продукты прошлых демо-наборов выключаются — подбор идёт только по текущему каталогу."""
    existing = {p.slug: p for p in await session.scalars(select(CreditProduct))}
    for data in CREDIT_PRODUCTS:
        if product := existing.pop(data["slug"], None):
            for field, value in data.items():
                setattr(product, field, value)
            product.is_active = True
        else:
            session.add(CreditProduct(**data))
    for outdated in existing.values():
        outdated.is_active = False
    await session.commit()
    return len(CREDIT_PRODUCTS)


async def seed_companies(session: AsyncSession) -> int:
    """Демо-компании. Upsert по коду (slug), а компания прошлой версии с тем же названием
    получает код: повтор обновляет, а не дублирует. Показатели демо-компании заменяются целиком."""
    by_slug = {c.slug: c for c in await session.scalars(select(Company))}
    by_name = {c.name: c for c in by_slug.values()}
    for data in DEMO_COMPANIES:
        fields = {key: value for key, value in data.items() if key != "finances"}
        company = by_slug.get(data["slug"]) or by_name.get(data["name"])
        if company:
            for field, value in fields.items():
                setattr(company, field, value)
            await session.execute(delete(CompanyFinance).where(CompanyFinance.company_id == company.id))
        else:
            company = Company(id=uuid.uuid4(), **fields)
            session.add(company)
        await session.flush()  # компания должна появиться в БД раньше своих показателей

        previous_profit = None
        for month, revenue, profit in data["finances"]:
            pmkm = None if previous_profit is None else calc_pmkm(previous_profit, profit)
            session.add(
                CompanyFinance(company_id=company.id, month=month, revenue=revenue, profit=profit, pmkm=pmkm)
            )
            previous_profit = profit
    await session.commit()
    return len(DEMO_COMPANIES)


async def seed_demo() -> tuple[int, int]:
    """Весь демо-набор. Возвращает (продуктов в каталоге, демо-компаний)."""
    async with CatalogSessionFactory() as session:
        products = await seed_credit_products(session)
    async with CoreSessionFactory() as session:
        companies = await seed_companies(session)
    return products, companies


async def main() -> None:
    try:
        products, companies = await seed_demo()
    finally:
        await catalog_engine.dispose()
        await core_engine.dispose()
    print(f"Демо-данные: продуктов в каталоге — {products}, компаний — {companies}")


if __name__ == "__main__":
    asyncio.run(main())
