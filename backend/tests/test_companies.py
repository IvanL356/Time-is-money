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


async def test_companies_are_public(client: AsyncClient):
    # Входа нет: список компаний открыт, коды совпадают с фронтендом (src/data/profiles.ts)
    resp = await client.get("/api/companies")
    assert resp.status_code == 200
    assert [company["name"] for company in resp.json()] == DEMO_NAMES
    assert [company["slug"] for company in resp.json()] == ["cafe", "shop", "build"]
    assert set(resp.json()[0]) == {
        "id",
        "slug",
        "legal_form",
        "name",
        "activity",
        "business_age_months",
        "created_at",
    }


async def test_company_by_slug_or_id(client: AsyncClient, companies: dict):
    cafe = companies["cafe"]
    for ref in ("cafe", "CAFE", cafe["id"]):
        resp = await client.get(f"/api/companies/{ref}")
        assert (resp.status_code, resp.json()) == (200, cafe), ref
    assert (cafe["legal_form"], cafe["activity"], cafe["business_age_months"]) == (
        "ip",
        "Общественное питание",
        38,
    )
    for ref in ("bakery", str(uuid.uuid4())):
        resp = await client.get(f"/api/companies/{ref}")
        assert (resp.status_code, resp.json()["code"]) == (404, "company_not_found"), ref


async def test_companies_cannot_be_changed_through_api(client: AsyncClient):
    # Компании и показатели ведёт Data: без входа API их только читает
    resp = await client.post("/api/companies", json={"legal_form": "ip", "name": "Новая", "activity": "Кафе"})
    assert (resp.status_code, resp.json()["code"]) == (405, "method_not_allowed")


async def test_finances_for_last_six_months(client: AsyncClient):
    resp = await client.get("/api/companies/cafe/finances")
    assert resp.status_code == 200
    body = resp.json()

    # В демо 7 месяцев (как во фронтенде) — показываем последние 6, от старого к новому
    assert [month["month"] for month in body["months"]] == [
        "2025-10-01",
        "2025-11-01",
        "2025-12-01",
        "2026-01-01",
        "2026-02-01",
        "2026-03-01",
    ]
    assert body["months"][-1] == {"month": "2026-03-01", "revenue": 1_580_000, "profit": 251_000, "pmkm": 8.2}
    assert [month["pmkm"] for month in body["months"]] == [7.5, 8.1, 10.2, 4.4, 8.4, 8.2]
    assert body["pmkm"] == 8.2
    assert body["recommended_strategy"] == "growth"


@pytest.mark.parametrize(
    ("slug", "strategy"),
    [
        ("cafe", "growth"),  # ПМкМ в стабильном плюсе — во фронтенде тоже «Нарастить выручку»
        ("build", "balance"),  # ПМкМ то в плюсе, то в минусе
        ("shop", "profitability"),  # прибыль падает каждый месяц — «Выйти в плюс»
    ],
)
async def test_recommended_strategy_by_pmkm(client: AsyncClient, slug: str, strategy: str):
    body = (await client.get(f"/api/companies/{slug}/finances")).json()
    assert body["recommended_strategy"] == strategy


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

INSERT_COMPANY = text(
    "INSERT INTO companies (id, slug, legal_form, name, activity, business_age_months) "
    "VALUES (:id, :slug, :legal_form, :name, :activity, :business_age_months)"
)
INSERT_FINANCE = text(
    "INSERT INTO company_finances (company_id, month, revenue, profit, pmkm) "
    "VALUES (:company_id, :month, :revenue, :profit, :pmkm)"
)


def company_row(**overrides) -> dict:
    # SQLite хранит UUID как 32 hex-символа; в PostgreSQL — gen_random_uuid()
    row = {
        "id": uuid.uuid4().hex,
        "slug": f"check-{uuid.uuid4().hex[:8]}",
        "legal_form": "ip",
        "name": uuid.uuid4().hex,
        "activity": "Проверка",
        "business_age_months": None,
    }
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
    async with core_engine.connect() as connection:
        transaction = await connection.begin()
        row = company_row(legal_form="ooo", business_age_months=0)
        await connection.execute(INSERT_COMPANY, row)
        await connection.execute(INSERT_FINANCE, finance_row(row["id"]) | {"profit": -5_000, "pmkm": None})
        await transaction.rollback()  # не оставляем строку в списке компаний других тестов


@pytest.mark.parametrize(
    "broken",
    [
        {"legal_form": "ao"},  # в кабинете — только ИП или ООО
        {"legal_form": "ИП"},  # значения — латиницей
        {"name": "  "},
        {"activity": ""},
        {"slug": " "},
        {"slug": "cafe"},  # код уже занят демо-компанией
        {"business_age_months": -1},
    ],
)
async def test_broken_company_is_rejected(broken: dict):
    with pytest.raises(IntegrityError):
        async with core_engine.begin() as connection:
            await connection.execute(INSERT_COMPANY, company_row() | broken)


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
