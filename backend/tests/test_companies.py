import os
import uuid
from datetime import date

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.database import core_engine
from app.modules.companies.domain.constants import Strategy
from app.modules.companies.domain.rules import (
    calc_pmkm,
    estimate_annual_revenue,
    format_percent,
    recommend_strategy,
)
from app.modules.companies.domain.values import FinanceMonth

DEMO_NAMES = ["Кофейня «Зерно»", "Магазин «Уют»", "ООО «СтройДом»"]  # по алфавиту, как в ответе
COMPANY = {"legal_form": "ip", "name": "Пекарня «Колос»", "activity": "Общественное питание"}


async def test_list_shows_own_companies(demo_client: AsyncClient, auth_client: AsyncClient):
    resp = await demo_client.get("/api/v1/companies")
    assert resp.status_code == 200
    assert [company["name"] for company in resp.json()] == DEMO_NAMES
    assert set(resp.json()[0]) == {
        "id",
        "slug",
        "legal_form",
        "name",
        "activity",
        "inn",
        "ogrn",
        "registration_date",
        "business_age_months",
        "okved",
        "employees_count",
        "existing_debt",
        "monthly_debt_payment",
        "declared_annual_revenue",
        "created_at",
        "membership",
    }
    assert resp.json()[0]["membership"]["role"] == "owner"
    assert "submit_application" in resp.json()[0]["membership"]["permissions"]
    # У нового пользователя компаний нет — чужие в список не попадают
    assert (await auth_client.get("/api/v1/companies")).json() == []


async def test_create_update_delete_own_company(auth_client: AsyncClient):
    resp = await auth_client.post("/api/v1/companies", json=COMPANY)
    assert resp.status_code == 201
    company = resp.json()
    assert {key: company[key] for key in COMPANY} == COMPANY

    resp = await auth_client.patch(
        f"/api/v1/companies/{company['id']}", json={"activity": "Пекарня", "legal_form": "ooo"}
    )
    assert resp.status_code == 200
    assert (resp.json()["activity"], resp.json()["legal_form"], resp.json()["name"]) == (
        "Пекарня",
        "ooo",
        COMPANY["name"],
    )

    assert [c["id"] for c in (await auth_client.get("/api/v1/companies")).json()] == [company["id"]]
    assert (await auth_client.delete(f"/api/v1/companies/{company['id']}")).status_code == 204
    assert (await auth_client.get(f"/api/v1/companies/{company['id']}")).status_code == 404


async def test_company_names_unique_per_owner(auth_client: AsyncClient):
    first = (await auth_client.post("/api/v1/companies", json=COMPANY)).json()
    resp = await auth_client.post("/api/v1/companies", json=COMPANY | {"name": "  Пекарня «Колос»  "})
    assert resp.status_code == 409
    assert resp.json()["code"] == "company_name_taken"

    second = (await auth_client.post("/api/v1/companies", json=COMPANY | {"name": "Пекарня №2"})).json()
    resp = await auth_client.patch(f"/api/v1/companies/{second['id']}", json={"name": first["name"]})
    assert resp.status_code == 409


@pytest.mark.parametrize(
    ("broken", "field"),
    [({"legal_form": "ao"}, "legal_form"), ({"name": "   "}, "name"), ({"activity": ""}, "activity")],
)
async def test_company_validation(auth_client: AsyncClient, broken: dict, field: str):
    resp = await auth_client.post("/api/v1/companies", json=COMPANY | broken)
    assert resp.status_code == 422
    assert [error["field"] for error in resp.json()["errors"]] == [field]


async def test_finances_for_last_six_months(demo_client: AsyncClient, companies: dict):
    coffee = companies["Кофейня «Зерно»"]
    resp = await demo_client.get(f"/api/v1/companies/{coffee['id']}/finances")
    assert resp.status_code == 200
    body = resp.json()

    # В демо 7 месяцев — показываем последние 6, от старого к новому
    assert [month["month"] for month in body["months"]] == [
        "2026-04-01",
        "2026-05-01",
        "2026-06-01",
        "2026-07-01",
        "2026-08-01",
        "2026-09-01",
    ]
    assert body["months"][-1] == {"month": "2026-09-01", "revenue": 1_240_000, "profit": 152_000, "pmkm": 7.8}
    assert [month["pmkm"] for month in body["months"]] == [7.9, -7.9, 18.0, -8.5, -6.0, 7.8]
    assert body["pmkm"] == 7.8
    assert body["recommended_strategy"] == "balance"


@pytest.mark.parametrize(
    ("name", "strategy"),
    [
        ("Кофейня «Зерно»", "balance"),  # ПМкМ то в плюсе, то в минусе
        ("ООО «СтройДом»", "growth"),  # ПМкМ в стабильном плюсе
        ("Магазин «Уют»", "profitability"),  # ПМкМ в минусе 5 месяцев из 6
    ],
)
async def test_recommended_strategy_by_pmkm(
    demo_client: AsyncClient, companies: dict, name: str, strategy: str
):
    body = (await demo_client.get(f"/api/v1/companies/{companies[name]['id']}/finances")).json()
    assert body["recommended_strategy"] == strategy


async def test_new_company_has_no_finances(auth_client: AsyncClient):
    company = (await auth_client.post("/api/v1/companies", json=COMPANY)).json()
    body = (await auth_client.get(f"/api/v1/companies/{company['id']}/finances")).json()
    assert (body["months"], body["pmkm"], body["recommended_strategy"]) == ([], None, None)


@pytest.mark.parametrize(
    ("pmkm", "expected"),
    [
        ([5.0, 3.2, 8.1], Strategy.GROWTH),
        ([-5.0, -3.0, 2.0, -1.0], Strategy.PROFITABILITY),
        ([-5.0, 3.0, -2.0, 4.0], Strategy.BALANCE),  # поровну — нестабильно
        ([4.0, 0.0, 6.0], Strategy.BALANCE),  # ноль — уже не «стабильный плюс»
        ([None, 5.0, 4.0, None, 2.0], Strategy.GROWTH),  # месяцы без ПМкМ пропускаем
        ([5.0, None, 4.0], None),  # меньше 3 значений — мало данных
    ],
)
def test_strategy_rule(pmkm: list, expected: Strategy | None):
    finances = [
        FinanceMonth(month=date(2026, number, 1), revenue=1_000_000, profit=100_000, pmkm=value)
        for number, value in enumerate(pmkm, start=1)
    ]
    assert recommend_strategy(finances) == expected


@pytest.mark.parametrize(
    ("previous", "current", "expected"),
    [
        (140_000, 151_000, 7.9),
        (151_000, 139_000, -7.9),
        (-100_000, -50_000, 50.0),  # убыток сократился — рост
        (-100_000, 50_000, 150.0),
        (100_000, -50_000, -150.0),
        (0, 10_000, None),  # от нуля процент не посчитать
    ],
)
def test_pmkm_formula(previous: int, current: int, expected: float | None):
    assert calc_pmkm(previous, current) == expected


def test_annual_revenue_and_percent_format():
    month = FinanceMonth(month=date(2026, 9, 1), revenue=1_000_000, profit=0, pmkm=None)
    assert estimate_annual_revenue([month] * 12) == 12_000_000
    assert estimate_annual_revenue([month] * 6) == 12_000_000  # меньше года — пересчёт на год
    assert estimate_annual_revenue([]) == 0
    assert (format_percent(7.8), format_percent(-6.0)) == ("+7,8%", "−6,0%")


# --- Data пишет в таблицы напрямую: база сама отбрасывает неверные строки ----------------

COMPANY_COLUMNS = (
    "id",
    "legal_form",
    "name",
    "activity",
    "inn",
    "ogrn",
    "employees_count",
    "existing_debt",
    "monthly_debt_payment",
)
INSERT_COMPANY = text(
    f"INSERT INTO companies ({', '.join(COMPANY_COLUMNS)}) "
    f"VALUES ({', '.join(':' + column for column in COMPANY_COLUMNS)})"
)
INSERT_MEMBER = text(
    "INSERT INTO company_members (company_id, user_id, role, can_submit) "
    "VALUES (:company_id, :user_id, :role, :can_submit)"
)
INSERT_FINANCE = text(
    "INSERT INTO company_finances (company_id, month, revenue, profit, pmkm) "
    "VALUES (:company_id, :month, :revenue, :profit, :pmkm)"
)


async def demo_owner_id() -> str:
    async with core_engine.connect() as connection:
        query = text("SELECT id FROM users WHERE email = :email")
        return await connection.scalar(query, {"email": os.environ["DEMO_USER_EMAIL"]})


def company_row(**overrides) -> dict:
    # SQLite хранит UUID как 32 hex-символа; в PostgreSQL — gen_random_uuid()
    row = {
        "id": uuid.uuid4().hex,
        "legal_form": "ip",
        "name": uuid.uuid4().hex,
        "activity": "Проверка",
        "inn": None,
        "ogrn": None,
        "employees_count": 3,
        "existing_debt": 0,
        "monthly_debt_payment": 0,
    }
    return row | overrides


def member_row(company_id: str, user_id: str, **overrides) -> dict:
    row = {"company_id": company_id, "user_id": user_id, "role": "accountant", "can_submit": False}
    return row | overrides


def finance_row(company_id: str) -> dict:
    return {
        "company_id": company_id,
        "month": "2026-09-01",
        "revenue": 100_000,
        "profit": 10_000,
        "pmkm": 5.0,
    }


async def test_valid_rows_are_accepted():
    owner_id = await demo_owner_id()
    async with core_engine.connect() as connection:
        transaction = await connection.begin()
        row = company_row(legal_form="ooo", inn="0009876547", ogrn="1210009876548")
        await connection.execute(INSERT_COMPANY, row)
        owner = member_row(row["id"], owner_id, role="owner", can_submit=True)
        await connection.execute(INSERT_MEMBER, owner)
        await connection.execute(INSERT_FINANCE, finance_row(row["id"]) | {"profit": -5_000, "pmkm": None})
        await transaction.rollback()  # не оставляем строку в списке компаний других тестов


@pytest.mark.parametrize(
    "broken",
    [
        {"legal_form": "ao"},  # в кабинете — только ИП или ООО
        {"legal_form": "ИП"},  # значения — латиницей
        {"name": "  "},
        {"activity": ""},
        {"inn": "0001543218"},  # у ИП ИНН из 12 цифр, а не 10
        {"inn": "00012030401X"},  # только цифры
        {"legal_form": "ooo", "ogrn": "321000002030403"},  # у ООО ОГРН из 13 цифр
        {"existing_debt": -1},
        {"employees_count": -5},
    ],
)
async def test_broken_company_is_rejected(broken: dict):
    with pytest.raises(IntegrityError):
        async with core_engine.begin() as connection:
            await connection.execute(INSERT_COMPANY, company_row(**broken))


async def test_company_inn_is_unique():
    """Компания одна на ИНН: «СтройДом» уже есть у демо-пользователя."""
    with pytest.raises(IntegrityError):
        async with core_engine.begin() as connection:
            await connection.execute(INSERT_COMPANY, company_row(legal_form="ooo", inn="0001543218"))


@pytest.mark.parametrize(
    "broken",
    [
        {"user_id": uuid.uuid4().hex},  # нет такого пользователя
        {"role": "director"},  # роли — owner, accountant, employee
        {"role": "owner", "can_submit": False},  # собственник всегда может подать заявку
    ],
)
async def test_broken_member_is_rejected(broken: dict):
    owner_id = await demo_owner_id()
    with pytest.raises(IntegrityError):
        async with core_engine.begin() as connection:
            row = company_row()
            await connection.execute(INSERT_COMPANY, row)
            await connection.execute(INSERT_MEMBER, member_row(row["id"], owner_id) | broken)


@pytest.mark.parametrize(
    "broken",
    [
        {"revenue": -1},
        {"month": "2026-09-15"},  # месяц — только первым числом
        {"company_id": uuid.uuid4().hex},  # нет такой компании
    ],
)
async def test_broken_finance_is_rejected(broken: dict):
    with pytest.raises(IntegrityError):
        async with core_engine.begin() as connection:
            row = company_row()
            await connection.execute(INSERT_COMPANY, row)
            await connection.execute(INSERT_FINANCE, finance_row(row["id"]) | broken)
