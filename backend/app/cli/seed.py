"""Демо-данные для своей локальной базы: python -m app.cli.seed

* каталог кредитов (БД catalog);
* демо-пользователь прошлой версии и его три компании;
* синтетический мир (synthetic/): компании сценариев проверки, фоновые клиенты банка с
  владельцами, тестовые учётные записи всех ролей (docs/TEST_DATA.md).

Все тестовые учётные записи входят с паролем DEMO_USER_PASSWORD. Повторный запуск обновляет
строки, а не дублирует их. На общей базе команды каталог и показатели ведёт Data — туда демо
не заливаем.
"""

import asyncio
import uuid
from dataclasses import dataclass
from datetime import date

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import CatalogSessionFactory, CoreSessionFactory, catalog_engine, core_engine
from app.modules.catalog.infrastructure.models import CreditProduct
from app.modules.catalog.infrastructure.seed_data import CREDIT_PRODUCTS
from app.modules.companies.domain.constants import LegalForm, MemberRole
from app.modules.companies.domain.rules import calc_pmkm
from app.modules.companies.infrastructure.models import Company, CompanyFinance, CompanyMember
from app.modules.companies.infrastructure.seed_data import DEMO_COMPANIES
from app.modules.identity.domain.constants import UserRole
from app.modules.identity.infrastructure import repository as users
from app.modules.identity.infrastructure.models import User
from app.modules.identity.infrastructure.security import hash_password
from synthetic.config import world_from_settings
from synthetic.model import Group, World

# Клиенты банка — их заводим в БД. Компании «только в реестрах» (PROSPECT) остаются в моках,
# демо-компании прошлой версии (LEGACY) заводит seed_companies вместе с демо-пользователем
BANK_CLIENT_GROUPS = (Group.SCENARIO, Group.CLIENT)


class DemoConfig(BaseSettings):
    """Вход демо-пользователя, владельца демо-компаний. Значения — в .env (см. .env.example)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DEMO_USER_EMAIL: str = "demo@alfa-future.local"
    DEMO_USER_PASSWORD: str = "demo-alfa-future"  # и для всех тестовых учётных записей
    DEMO_USER_NAME: str = "Демо Предприниматель"


demo_settings = DemoConfig()


@dataclass(frozen=True)
class SeedSummary:
    products: int
    demo_companies: int
    synthetic_companies: int
    accounts: int


async def seed_credit_products(session: AsyncSession) -> int:
    """Upsert по slug: повторный запуск обновляет условия, а не дублирует продукты."""
    existing = {p.slug: p for p in await session.scalars(select(CreditProduct))}
    for data in CREDIT_PRODUCTS:
        if product := existing.get(data["slug"]):
            for field, value in data.items():
                setattr(product, field, value)
        else:
            session.add(CreditProduct(**data))
    await session.commit()
    return len(CREDIT_PRODUCTS)


async def seed_demo_user(session: AsyncSession) -> User:
    """Демо-пользователь; пароль приводится к DEMO_USER_PASSWORD при каждом запуске."""
    user = await users.get_by_email(session, demo_settings.DEMO_USER_EMAIL)
    password_hash = await hash_password(demo_settings.DEMO_USER_PASSWORD)
    if user is None:
        user = User(
            id=uuid.uuid4(),
            email=demo_settings.DEMO_USER_EMAIL.lower(),
            full_name=demo_settings.DEMO_USER_NAME,
            password_hash=password_hash,
        )
        users.add(session, user)
    else:
        user.password_hash = password_hash
        user.is_active = True
    await session.commit()
    return user


async def seed_companies(session: AsyncSession, owner_id: uuid.UUID) -> int:
    """Компании демо-пользователя (он — собственник). Upsert по названию и месяцу: повтор
    обновляет, а не дублирует."""
    query = (
        select(Company)
        .join(CompanyMember, CompanyMember.company_id == Company.id)
        .where(CompanyMember.user_id == owner_id)
    )
    existing = {c.name: c for c in await session.scalars(query)}
    for data in DEMO_COMPANIES:
        fields = {key: value for key, value in data.items() if key != "finances"}
        if company := existing.get(data["name"]):
            for field, value in fields.items():
                setattr(company, field, value)
        else:
            company = Company(id=uuid.uuid4(), **fields)
            session.add(company)
            session.add(
                CompanyMember(company_id=company.id, user_id=owner_id, role=MemberRole.OWNER, can_submit=True)
            )
            await session.flush()  # компания должна появиться в БД раньше своих показателей
        await _upsert_finances(session, company.id, data["finances"])
    await session.commit()
    return len(DEMO_COMPANIES)


async def seed_synthetic(session: AsyncSession, world: World) -> tuple[int, int]:
    """Клиенты банка из синтетического мира: учётные записи, компании, участники, показатели.
    Возвращает (компаний, учётных записей)."""
    password_hash = await hash_password(demo_settings.DEMO_USER_PASSWORD)  # один хеш на всех
    emails = [account.email for account in world.accounts]
    accounts = {
        user.email: user for user in await session.scalars(select(User).where(User.email.in_(emails)))
    }
    for account in world.accounts:
        user = accounts.get(account.email)
        if user is None:
            user = User(id=uuid.uuid4(), email=account.email)
            session.add(user)
            accounts[account.email] = user
        user.full_name = account.full_name
        user.role = UserRole(account.role)
        user.password_hash = password_hash
        user.is_active = True

    clients = [company for company in world.companies if company.group in BANK_CLIENT_GROUPS]
    inns = [company.inn for company in clients]
    stored = {row.inn: row for row in await session.scalars(select(Company).where(Company.inn.in_(inns)))}
    by_key: dict[str, Company] = {}
    for company in clients:
        row = stored.get(company.inn)
        if row is None:
            row = Company(id=uuid.uuid4(), inn=company.inn)
            session.add(row)
        row.legal_form = LegalForm(company.legal_form)
        row.name = company.name
        row.activity = company.activity
        row.ogrn = company.ogrn
        row.registration_date = company.registration_date
        row.okved = company.okved
        row.employees_count = company.employees_count
        row.existing_debt = company.existing_debt
        row.monthly_debt_payment = company.monthly_debt_payment
        by_key[company.key] = row
    await session.flush()  # компании и пользователи — раньше участников и показателей

    for account in world.accounts:
        for membership in account.memberships:
            company_id, user_id = by_key[membership.company_key].id, accounts[account.email].id
            member = await session.get(CompanyMember, (company_id, user_id))
            if member is None:
                member = CompanyMember(company_id=company_id, user_id=user_id)
                session.add(member)
            member.role = MemberRole(membership.role)
            member.can_submit = membership.can_submit
            member.position = membership.position

    for company in clients:
        months = [(month.month, month.revenue, month.profit) for month in company.finances]
        await _upsert_finances(session, by_key[company.key].id, months)
    await session.commit()
    return len(clients), len(world.accounts)


async def _upsert_finances(
    session: AsyncSession, company_id: uuid.UUID, months: list[tuple[date, int, int]]
) -> None:
    """Показатели по месяцам; ПМкМ считается по той же формуле, что у Data (calc_pmkm)."""
    rows = await session.scalars(select(CompanyFinance).where(CompanyFinance.company_id == company_id))
    existing = {row.month: row for row in rows}
    previous_profit = None
    for month, revenue, profit in months:
        values = {
            "revenue": revenue,
            "profit": profit,
            "pmkm": None if previous_profit is None else calc_pmkm(previous_profit, profit),
        }
        if row := existing.get(month):
            for field, value in values.items():
                setattr(row, field, value)
        else:
            session.add(CompanyFinance(company_id=company_id, month=month, **values))
        previous_profit = profit


async def seed_demo(world: World | None = None) -> SeedSummary:
    """Весь демо-набор: каталог, демо-пользователь с компаниями и синтетический мир."""
    async with CatalogSessionFactory() as session:
        products = await seed_credit_products(session)
    async with CoreSessionFactory() as session:
        user = await seed_demo_user(session)
        demo_companies = await seed_companies(session, user.id)
        synthetic_companies, accounts = await seed_synthetic(session, world or world_from_settings())
    return SeedSummary(products, demo_companies, synthetic_companies, accounts)


async def main() -> None:
    try:
        summary = await seed_demo()
    finally:
        await catalog_engine.dispose()
        await core_engine.dispose()
    print(
        f"Демо-данные: продуктов в каталоге — {summary.products}, компаний демо-пользователя — "
        f"{summary.demo_companies}, синтетических компаний — {summary.synthetic_companies}, "
        f"учётных записей — {summary.accounts}"
    )
    print("Вход: docs/TEST_DATA.md (пароль всех тестовых учётных записей — DEMO_USER_PASSWORD)")


if __name__ == "__main__":
    asyncio.run(main())
