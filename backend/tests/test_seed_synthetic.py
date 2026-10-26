"""Синтетический мир в БД: тестовые учётные записи всех ролей, компании сценариев и их участники.
Базу заполнил conftest (seed_demo); здесь — что получилось и что повтор ничего не дублирует."""

import os

from httpx import AsyncClient
from sqlalchemy import func, select

from app.cli.seed import seed_synthetic
from app.core.database import CoreSessionFactory
from app.modules.companies.infrastructure.models import Company, CompanyFinance, CompanyMember
from app.modules.identity.infrastructure.models import User
from synthetic.config import world_from_settings
from synthetic.model import Group
from synthetic.specs import OWNER_EMAIL, TEST_DOMAIN
from tests.conftest import login

WORLD = world_from_settings()
SCENARIO_INNS = {company.inn for company in WORLD.companies if company.group == Group.SCENARIO}
PROSPECT_INNS = {company.inn for company in WORLD.companies if company.group == Group.PROSPECT}
PASSWORD = os.environ["DEMO_USER_PASSWORD"]


async def as_user(client: AsyncClient, name: str) -> AsyncClient:
    return await login(client, f"{name}@{TEST_DOMAIN}", PASSWORD)


async def test_test_accounts_have_roles():
    async with CoreSessionFactory() as session:
        rows = await session.execute(select(User.email, User.role).where(User.email.like(f"%@{TEST_DOMAIN}")))
        roles = dict(rows.all())
    assert roles == {
        f"owner@{TEST_DOMAIN}": "client",
        f"accountant@{TEST_DOMAIN}": "client",
        f"employee@{TEST_DOMAIN}": "client",
        f"manager@{TEST_DOMAIN}": "manager",
        f"manager2@{TEST_DOMAIN}": "manager",
        f"analyst@{TEST_DOMAIN}": "analyst",
    }


async def test_test_accounts_can_sign_in(client: AsyncClient):
    """Почта тестовых учётных записей — в служебном домене .test: вход и /auth/me с ней работают."""
    for name, role in [("owner", "client"), ("manager", "manager"), ("analyst", "analyst")]:
        async with await as_user(client, name) as user:
            resp = await user.get("/api/v1/auth/me")
            assert resp.status_code == 200, name
            assert (resp.json()["email"], resp.json()["role"]) == (f"{name}@{TEST_DOMAIN}", role)


async def test_bank_clients_are_seeded_prospects_are_not():
    async with CoreSessionFactory() as session:
        inns = set(await session.scalars(select(Company.inn).where(Company.inn.is_not(None))))
        seeded_prospects = await session.scalar(
            select(func.count())
            .select_from(Company)
            .join(CompanyMember, CompanyMember.company_id == Company.id)
            .join(User, User.id == CompanyMember.user_id)
            .where(Company.inn.in_(PROSPECT_INNS), User.email.like("%.test"))
        )
        scenario_finances = await session.scalar(
            select(func.count())
            .select_from(CompanyFinance)
            .join(Company, Company.id == CompanyFinance.company_id)
            .where(Company.inn.in_(SCENARIO_INNS))
        )
    assert inns >= SCENARIO_INNS
    # Будущие клиенты есть только в реестрах; в БД их может завести сам пользователь (тесты профиля)
    assert seeded_prospects == 0
    assert scenario_finances == 6 * 24


async def test_seed_is_idempotent():
    async with CoreSessionFactory() as session:
        before = await session.scalar(select(func.count()).select_from(CompanyMember))
        companies, accounts = await seed_synthetic(session, WORLD)
        after = await session.scalar(select(func.count()).select_from(CompanyMember))
        users = await session.scalar(select(func.count()).select_from(User).where(User.email.like("%.test")))
    assert before == after
    assert (companies, accounts, users) == (26, len(WORLD.accounts), len(WORLD.accounts))


async def test_roles_in_cabinet(client: AsyncClient):
    owner = await login(client, OWNER_EMAIL, PASSWORD)
    accountant = await as_user(client, "accountant")
    employee = await as_user(client, "employee")
    manager = await as_user(client, "manager")
    async with owner, accountant, employee, manager:
        owned = {c["name"]: c for c in (await owner.get("/api/v1/companies")).json()}
        assert len(owned) == 6
        assert sorted(c["name"] for c in (await accountant.get("/api/v1/companies")).json()) == [
            "ООО «Северный Хлеб»",
            "ООО «ТехноСклад»",
        ]
        assert (await manager.get("/api/v1/companies")).json() == [], "сотрудник банка — не участник компаний"

        motor = owned["ООО «Мотор Сервис»"]["id"]
        resp = await employee.patch(f"/api/v1/companies/{motor}", json={"activity": "Шиномонтаж"})
        assert (resp.status_code, resp.json()["code"]) == (403, "company_permission_denied")
        bread = owned["ООО «Северный Хлеб»"]["id"]
        assert (await accountant.get(f"/api/v1/companies/{bread}/finances")).status_code == 200
        resp = await accountant.delete(f"/api/v1/companies/{bread}")
        assert resp.status_code == 403


async def test_accountant_authority_differs_by_company():
    async with CoreSessionFactory() as session:
        rows = await session.execute(
            select(Company.name, CompanyMember.can_submit)
            .join(CompanyMember, CompanyMember.company_id == Company.id)
            .join(User, User.id == CompanyMember.user_id)
            .where(User.email == f"accountant@{TEST_DOMAIN}")
        )
        authority = dict(rows.all())
    assert authority == {"ООО «Северный Хлеб»": False, "ООО «ТехноСклад»": True}
